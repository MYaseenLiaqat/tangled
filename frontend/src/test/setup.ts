import "@testing-library/jest-dom/vitest";

// Newer Node versions (25+) ship their own `localStorage`, which can hide jsdom's and be unusable
// without a storage file. Provide an in-memory one only when it is missing (no effect on Node 20).
if (typeof globalThis.localStorage?.getItem !== "function") {
  const store = new Map<string, string>();
  const memoryStorage: Storage = {
    get length() { return store.size; },
    clear: () => store.clear(),
    getItem: key => store.get(key) ?? null,
    key: index => Array.from(store.keys())[index] ?? null,
    removeItem: key => { store.delete(key); },
    setItem: (key, value) => { store.set(key, String(value)); },
  };
  Object.defineProperty(globalThis, "localStorage", { value: memoryStorage, configurable: true });
}
