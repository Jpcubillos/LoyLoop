import { createContext, PropsWithChildren, useCallback, useContext, useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { supabase } from "@/lib/supabase";

type State = Record<string, unknown>;
const TabUiContext = createContext<{state:State;setState:Dispatch<SetStateAction<State>>} | null>(null);
// Only presentation preferences; never retain profiles, balances, JWTs or claims here.
export function TabUiProvider({children}:PropsWithChildren) {
  const [state,setState]=useState<State>({});
  useEffect(()=>{
    let userId:string|null|undefined;
    const {data:{subscription}}=supabase.auth.onAuthStateChange((_event,session)=>{
      const next=session?.user.id??null;
      if(userId!==undefined && userId!==next) setState({});
      userId=next;
    });
    return ()=>subscription.unsubscribe();
  },[]);
  return <TabUiContext.Provider value={{state,setState}}>{children}</TabUiContext.Provider>;
}
export function useTabUiState<T>(key:string, initial:T):[T,Dispatch<SetStateAction<T>>] {
  const context=useContext(TabUiContext);
  if(!context) throw new Error("TabUiProvider is required");
  const {state,setState}=context;
  const value=(state[key] as T|undefined)??initial;
  const setValue=useCallback<Dispatch<SetStateAction<T>>>(next=>{
    setState(old=>({...old,[key]:typeof next==='function'?(next as (prior:T)=>T)((old[key] as T|undefined)??initial):next}));
  },[key,initial,setState]);
  return [value,setValue];
}
