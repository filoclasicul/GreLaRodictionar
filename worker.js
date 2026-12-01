import { onRequestPost } from './functions/api/feedback.js';

export default {
  async fetch(request, env, context) {
    const url = new URL(request.url);

    if (url.pathname === '/api/feedback') {
      if (request.method === 'POST') {
        return onRequestPost({ request, env, context });
      }
      return new Response(JSON.stringify({ error: 'Metoda nu este permisă.' }), {
        status: 405,
        headers: {
          'Content-Type': 'application/json; charset=utf-8',
          Allow: 'POST'
        }
      });
    }

    return env.ASSETS.fetch(request);
  }
};
