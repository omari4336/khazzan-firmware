import { useCallback, useEffect, useRef, useState } from "react";
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[], pollMs?: number) {
 const [data,setData]=useState<T|null>(null),[error,setError]=useState<string|null>(null),[loading,setLoading]=useState(true);
 const fnRef=useRef(fn),generation=useRef(0),request=useRef(0);fnRef.current=fn;
 const reload=useCallback(async()=>{const gen=generation.current,id=++request.current;try{const result=await fnRef.current();if(gen===generation.current&&id===request.current){setData(result);setError(null);}}catch(e){if(gen===generation.current&&id===request.current)setError(e instanceof Error?e.message:String(e));}finally{if(gen===generation.current&&id===request.current)setLoading(false);}},[]);
 useEffect(()=>{generation.current++;setData(null);setError(null);setLoading(true);void reload();const timer=pollMs?window.setInterval(reload,pollMs):undefined;return()=>{generation.current++;if(timer)clearInterval(timer);};},deps);
 return {data,error,loading,reload,setData};
}
