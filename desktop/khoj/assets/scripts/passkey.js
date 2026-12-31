// Some sites ask for a passkey the moment they open, and Windows answers with a window over everything.
// Chrome shows such early requests quietly inside the login field. The engine cannot, so they wait for a click instead.
(() => {
  const box = window.CredentialsContainer?.prototype;
  if (!box || box.get.khoj) return;
  const real = box.get;
  const get = function get(options) {
    if (!options?.publicKey) return real.apply(this, arguments);
    if (options.mediation === 'conditional') {      // "tell me if the user picks one some day": never, unless the site gives up
      return new Promise((_, no) => options.signal?.addEventListener('abort', () => no(options.signal.reason)));
    }
    if (!navigator.userActivation?.hasBeenActive) return Promise.reject(new DOMException('The operation either timed out or was not allowed.', 'NotAllowedError'));
    return real.apply(this, arguments);
  };
  Object.defineProperty(get, 'khoj', { value: true });
  box.get = get;
  if (window.PublicKeyCredential) PublicKeyCredential.isConditionalMediationAvailable = async () => false;
})();
