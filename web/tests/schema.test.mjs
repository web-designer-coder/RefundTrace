import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {randomUUID} from 'node:crypto'
import {PGlite} from '@electric-sql/pglite'
import {Client} from 'pg'

async function connect(t) {
  if (!process.argv.includes('--postgres')) {
    const db = new PGlite()
    t.after(() => db.close())
    return db
  }

  // Only target the local Compose service. Never use application tables.
  const client = new Client({
    host: '127.0.0.1',
    port: Number(process.env.REFUNDTRACE_DB_PORT || 15432),
    user: 'refundtrace',
    database: 'refundtrace_dev',
    password: process.env.POSTGRES_PASSWORD,
    connectionTimeoutMillis: 5000,
  })
  await client.connect()
  const schema = 'rt_test_' + randomUUID().replaceAll('-', '')
  let created = false
  t.after(async () => {
    try {
      if (created) {
        await client.query('ROLLBACK')
        await client.query('DROP SCHEMA ' + schema + ' CASCADE')
      }
    } finally {
      await client.end()
    }
  })
  const version = await client.query('SHOW server_version')
  t.diagnostic('Local PostgreSQL ' + version.rows[0].server_version)
  await client.query('CREATE SCHEMA ' + schema)
  created = true
  await client.query('SET search_path TO ' + schema)
  return {exec: sql => client.query(sql), query: sql => client.query(sql)}
}

test('PostgreSQL design enforces tenant links, replay keys and approval identity',async t=>{
  const sql=await readFile(new URL('../../db/schema.sql',import.meta.url),'utf8')
  const db=await connect(t)
  await db.exec(sql)
  await db.exec(`
    INSERT INTO tenant VALUES ('shop'),('other');
    INSERT INTO membership VALUES ('shop','op','approver');
    INSERT INTO merchant_order VALUES ('shop','8231','acct_11');
    INSERT INTO ticket VALUES ('shop','0482','8231','closed');
    INSERT INTO obligation VALUES ('shop','obl_07','8231',240000,'INR');
    INSERT INTO attempt VALUES ('shop','a1','obl_07','stripe','re_test',240000,'failed');
    INSERT INTO investigation(tenant_id,id,ticket_id,obligation_id,order_id)
      VALUES ('shop','case1','0482','obl_07','8231');
  `)
  const event="INSERT INTO inbox(tenant_id,connector,event_id,occurred_at,body) VALUES ('shop','stripe','evt_72',now(),'{}')"
  await db.exec(event)
  await assert.rejects(db.exec(event),{code:'23505'})
  await db.exec(event.replace("'shop'","'other'"))
  await assert.rejects(db.exec("INSERT INTO ticket VALUES ('other','t','8231','closed')"),{code:'23503'})
  await assert.rejects(db.exec("INSERT INTO obligation VALUES ('shop','bad','8231',-3,'INR')"),{code:'23514'})
  await db.exec("INSERT INTO merchant_order VALUES ('shop','8299','acct_11'); INSERT INTO ticket VALUES ('shop','0499','8299','closed')")
  await assert.rejects(db.exec("INSERT INTO investigation(tenant_id,id,ticket_id,obligation_id,order_id) VALUES ('shop','case2','0499','obl_07','8299')"),{code:'23503'})
  const approval="INSERT INTO approval(tenant_id,id,case_id,actor_id,revision,draft_digest,policy_version,target) VALUES ('shop','ok','case1','op',1,'digest','v1','0482')"
  await assert.rejects(db.exec(approval.replace("'ok'","'wrong'").replace("'0482'","'0499'")),{code:'23503'})
  await db.exec(approval)
  await assert.rejects(db.exec(approval.replace("'ok'","'again'")),{code:'23505'})
  await db.exec("INSERT INTO outbox(tenant_id,approval_id,action_key) VALUES ('shop','ok','send1')")
  await assert.rejects(db.exec("INSERT INTO outbox(tenant_id,approval_id,action_key) VALUES ('shop','ok','send2')"),{code:'23505'})
  const {rows}=await db.query('SELECT state,revision FROM investigation')
  assert.deepEqual(rows,[{state:'investigating',revision:1}])
})

