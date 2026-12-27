import { useCallback, useEffect, useRef, useState } from "react";
import { Sidebar, type View } from "@/components/Sidebar";
import { CartPanel } from "@/features/cart/CartPanel";
import { ChatPage } from "@/features/chat/ChatPage";
import { OrdersPage } from "@/features/orders/OrdersPage";
import { FavoritesPage } from "@/features/favorites/FavoritesPage";
import { ProfilePage } from "@/features/profile/ProfilePage";
import { FavoritesContext, LangContext } from "@/contexts/AppContext";
import { useFavorites, useNotifications } from "@/hooks/useAccount";
import { useVoice } from "@/hooks/useVoice";
import { uiLang } from "@/lib/i18n";
import { useChat } from "@/hooks/useChat";
import { Auth } from "@/pages/Auth";
import { Landing } from "@/pages/Landing";
import { api, getToken, setToken } from "@/services/api";
import type { Cart, Language, User } from "@/types";

function Shell({ user, setUser, logout }: { user: User; setUser: (u: User) => void; logout: () => void }) {
  const [view, setView] = useState<View>("chat");
  const [cart, setCart] = useState<Cart | null>(null);
  const [convs, setConvs] = useState<{ id: string; title: string }[]>([]);
  const [orderVersion, setOrderVersion] = useState(0);
  const refreshCart = useCallback(() => { api.cart().then(setCart).catch(() => {}); }, []);
  const refreshConvs = useCallback(() => { api.conversations().then(setConvs).catch(() => {}); }, []);
  const onOrder = useCallback(() => setOrderVersion((v) => v + 1), []);
  const speakRef = useRef<(text: string, language: string) => void>();
  const onReply = useCallback((text: string, language: string) => speakRef.current?.(text, language), []);
  const chat = useChat(refreshCart, onOrder, refreshConvs, onReply);
  const lang = uiLang(user);
  const voice = useVoice({ lang, busy: chat.busy, onTranscript: chat.send });
  speakRef.current = voice.speak;
  const notif = useNotifications();
  const favs = useFavorites();
  const [focusOrder, setFocusOrder] = useState<string | null>(null);
  useEffect(() => { refreshCart(); refreshConvs(); }, [refreshCart, refreshConvs]);
  useEffect(() => { if (orderVersion) notif.refresh(); }, [orderVersion]);   // a just-placed/cancelled order => fresh notification
  const setLanguage = async (language: Language) => { try { setUser(await api.updateMe({ language })); } catch { /* keep current */ } };
  const ask = (text: string) => { setView("chat"); chat.send(text); };

  return (
    <LangContext.Provider value={lang}><FavoritesContext.Provider value={favs.api}>
    <div className="flex h-screen">
      <Sidebar user={user} view={view} setView={(v) => { if (v !== "orders") setFocusOrder(null); setView(v); }} notifications={notif.data}
        onOpenNotifications={() => { setFocusOrder(notif.data?.latest?.order_id ?? null); setView("orders"); }} conversations={convs} activeId={chat.conversationId}
        onNew={chat.reset} onOpen={(id) => chat.load(id)} onLogout={logout}
        onDelete={async (id) => { await api.deleteConversation(id); if (id === chat.conversationId) chat.reset(); refreshConvs(); }} />
      <main className="min-w-0 flex-1">
        {view === "chat" && <ChatPage chat={chat} voice={voice} language={user.language ?? "en"} onLanguage={setLanguage} />}
        {view === "orders" && <OrdersPage version={orderVersion} notifications={notif.data} onRead={(id) => notif.markRead(id)} focusOrderId={focusOrder} />}
        {view === "favorites" && <FavoritesPage data={favs.data} onAsk={ask} />}
        {view === "profile" && <ProfilePage user={user} onSaved={(u) => { setUser(u); refreshCart(); }} />}
      </main>
      <div className="hidden w-80 shrink-0 lg:block"><CartPanel cart={cart} refresh={refreshCart} /></div>
    </div>
    </FavoritesContext.Provider></LangContext.Provider>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(!getToken());
  const [auth, setAuth] = useState<null | "login" | "register">(null);
  useEffect(() => { if (getToken()) api.me().then(setUser).catch(() => setToken(null)).finally(() => setReady(true)); }, []);
  if (!ready) return <div className="flex h-screen items-center justify-center text-slate-400">Loading…</div>;
  if (user) return <Shell user={user} setUser={setUser} logout={() => { setToken(null); setUser(null); setAuth(null); }} />;
  if (auth) return <Auth initial={auth} onAuthed={setUser} onBack={() => setAuth(null)} />;
  return <Landing onStart={setAuth} />;
}
