export function onRequest({ request, next }) {
  const url = new URL(request.url);
  if (url.hostname === 'dictionar-greco-latin.pages.dev') {
    url.protocol = 'https:';
    url.hostname = 'greclaro.com';
    url.port = '';
    return Response.redirect(url.toString(), 308);
  }

  return next();
}
