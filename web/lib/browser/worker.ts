/** Runs the workspace away from the page, so that a large file does not freeze it. */
import { DataProblem } from "./read.ts";
import * as store from "./store.ts";

export type Method = "list" | "preview" | "save" | "report" | "table" | "remove";
export type Call = { id: number; method: Method; args: unknown[] };
export type Reply = { id: number; result?: unknown; error?: { message: string; option: string } };

addEventListener("message", async ({ data: { id, method, args } }: MessageEvent<Call>) => {
  let reply: Reply;
  try {
    reply = { id, result: await (store[method] as (...args: unknown[]) => Promise<unknown>)(...args) };
  } catch (error) {
    if (!(error instanceof DataProblem)) console.error(error);
    const message = error instanceof DataProblem ? error.message : "Something went wrong while reading the file. Nothing was saved";
    reply = { id, error: { message, option: error instanceof DataProblem ? error.option : "" } };
  }
  postMessage(reply);
});
