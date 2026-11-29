/** @vitest-environment jsdom */
import {afterEach,expect,it,vi} from "vitest";
import {visiblePolling,recoveringPolling} from "./visiblePolling";

afterEach(()=>{vi.useRealTimers();vi.restoreAllMocks();});
it("pauses hidden polling, resumes immediately, and never overlaps",async()=>{
 vi.useFakeTimers();
 let state:DocumentVisibilityState="visible";
 vi.spyOn(document,"visibilityState","get").mockImplementation(()=>state);
 let resolve:()=>void=()=>{};
 let signal:AbortSignal|undefined;
 const load=vi.fn((next:AbortSignal)=>{signal=next;return new Promise<void>(done=>{resolve=done;});});
 const stop=visiblePolling(load,1000);
 try{
  expect(load).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(3000);
  expect(load).toHaveBeenCalledTimes(1);
  resolve();await Promise.resolve();
  state="hidden";document.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(3000);
  expect(load).toHaveBeenCalledTimes(1);
  state="visible";document.dispatchEvent(new Event("visibilitychange"));
  expect(load).toHaveBeenCalledTimes(2);
  stop();expect(signal?.aborted).toBe(true);
  resolve();await vi.advanceTimersByTimeAsync(3000);
  expect(load).toHaveBeenCalledTimes(2);
 }finally{stop();}
});

it("recovers failed startup reads automatically and backs off without overlapping",async()=>{
 vi.useFakeTimers();
 vi.spyOn(document,"visibilityState","get").mockReturnValue("visible");
 const load=vi.fn<(signal:AbortSignal)=>Promise<boolean>>()
  .mockResolvedValueOnce(false).mockResolvedValueOnce(false).mockResolvedValue(true);
 const stop=recoveringPolling(load,60000);
 try{
  await vi.advanceTimersByTimeAsync(4999);
  expect(load).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(load).toHaveBeenCalledTimes(2);
  await vi.advanceTimersByTimeAsync(9999);
  expect(load).toHaveBeenCalledTimes(2);
  await vi.advanceTimersByTimeAsync(1);
  expect(load).toHaveBeenCalledTimes(3);
  await vi.advanceTimersByTimeAsync(59999);
  expect(load).toHaveBeenCalledTimes(3);
  await vi.advanceTimersByTimeAsync(1);
  expect(load).toHaveBeenCalledTimes(4);
 }finally{stop();}
});

it("pauses recovery while hidden, resumes on visibility and disposes pending work",async()=>{
 vi.useFakeTimers();
 let state:DocumentVisibilityState="visible";
 vi.spyOn(document,"visibilityState","get").mockImplementation(()=>state);
 let complete:(success:boolean)=>void=()=>{};
 let signal:AbortSignal|undefined;
 const load=vi.fn((next:AbortSignal)=>{signal=next;return new Promise<boolean>(resolve=>{complete=resolve;});});
 const stop=recoveringPolling(load,60000);
 try{
  window.dispatchEvent(new Event("online"));
  await vi.advanceTimersByTimeAsync(60000);
  expect(load).toHaveBeenCalledTimes(1);
  state="hidden";document.dispatchEvent(new Event("visibilitychange"));
  complete(false);await vi.advanceTimersByTimeAsync(60000);
  expect(load).toHaveBeenCalledTimes(1);
  state="visible";document.dispatchEvent(new Event("visibilitychange"));
  expect(load).toHaveBeenCalledTimes(2);
  stop();expect(signal?.aborted).toBe(true);
  complete(false);await vi.advanceTimersByTimeAsync(60000);
  expect(load).toHaveBeenCalledTimes(2);
 }finally{stop();}
});
