// A promise settled from outside: `promise` waits until `resolve()` is called.
export function deferred() {
  let resolve;
  const promise = new Promise((settle) => {
    resolve = settle;
  });
  return { promise, resolve };
}
