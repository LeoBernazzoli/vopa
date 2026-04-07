export {};

declare global {
  interface Window {
    __vopaFiles?: Record<string, File[]>;
  }
}
