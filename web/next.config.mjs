export default {
  devIndicators: false,
  poweredByHeader: false,
  turbopack: {root: new URL('../',import.meta.url).pathname.replace(/^\/(\w:)/, '$1')},
  async headers() {
    return [{source:'/:path*',headers:[
      {key:'X-Content-Type-Options',value:'nosniff'},
      {key:'X-Frame-Options',value:'DENY'},
      {key:'Referrer-Policy',value:'same-origin'},
      {key:'Content-Security-Policy',value:"frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'"},
    ]}]
  },
  async rewrites() {
    const api = process.env.REFUNDTRACE_API_URL || 'http://127.0.0.1:8100'
    return [{source:'/api/v1/:path*',destination:api+'/v1/:path*'}]
  },
}

