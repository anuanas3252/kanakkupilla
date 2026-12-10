import { callAll } from "@/shared/lib/callAll";

// Every live stream (an SSE connection, a WebRTC session) registers how to close itself, so
// sign-out can close them all. A closed stream is forgotten.
const closers = new Set<() => void>();

// Returns a function that forgets the stream, for a stream that closes by itself.
export function registerStream(close: () => void): () => void {
  closers.add(close);
  return () => {
    closers.delete(close);
  };
}

export function closeAllStreams(): void {
  const open = [...closers];
  closers.clear();
  callAll(open);
}
