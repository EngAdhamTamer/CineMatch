import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api";

const AuthCtx = createContext(null);
const MetaCtx = createContext(null);

export function AppProvider({ children }) {
  const [user, setUser] = useState(null);
  const [meta, setMeta] = useState(null);
  const [ready, setReady] = useState(false);

  const refreshUser = useCallback(async () => {
    if (!getToken()) return setUser(null);
    try {
      setUser(await api.get("/auth/me"));
    } catch {
      setUser(null);
    }
  }, []);

  useEffect(() => {
    Promise.all([api.get("/meta").then(setMeta).catch(() => {}), refreshUser()]).finally(() => setReady(true));
  }, [refreshUser]);

  const signIn = (res) => {
    setToken(res.token);
    setUser(res.user);
  };
  const signOut = () => {
    setToken(null);
    setUser(null);
  };

  return (
    <MetaCtx.Provider value={meta}>
      <AuthCtx.Provider value={{ user, ready, signIn, signOut, refreshUser }}>{children}</AuthCtx.Provider>
    </MetaCtx.Provider>
  );
}

export const useAuth = () => useContext(AuthCtx);
export const useMeta = () => useContext(MetaCtx);
