import { useEffect, useRef } from "react";
import { AppState, Platform } from "react-native";
import { supabase } from "@/lib/supabase";

export function SessionLifecycle() {
  const refreshingRef = useRef(false);

  useEffect(() => {
    if (Platform.OS === "web") return;
    function update(state: string) {
      if (state === "active") {
        if (!refreshingRef.current) {
          refreshingRef.current = true;
          try {
            supabase.auth.startAutoRefresh();
          } finally {
            refreshingRef.current = false;
          }
        }
      } else {
        supabase.auth.stopAutoRefresh();
      }
    }
    update(AppState.currentState);
    const listener = AppState.addEventListener("change", update);
    return () => {
      listener.remove();
      supabase.auth.stopAutoRefresh();
    };
  }, []);
  return null;
}
