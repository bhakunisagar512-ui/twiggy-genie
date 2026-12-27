import { useCallback, useEffect, useRef, useState } from "react";
import { Menu, Zap } from "lucide-react";
import { CartButton } from "@/components/CartButton";
import { MobileNav } from "@/components/MobileNav";
import { Sheet } from "@/components/Sheet";
import { Sidebar } from "@/components/Sidebar";
import { NavContext } from "@/contexts/NavContext";
import { NotificationsPage } from "@/features/notifications/NotificationsPage";
import { useKeyboardOpen } from "@/hooks/useViewport";
import { t as tr, type Key } from "@/lib/i18n";
import { useRoute, type View } from "@/lib/route";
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
  const { view, orderId, go } = useRoute();
  const [cart, setCart] = useState<Cart | null>(null);
  const [convs, setConvs] = useState<{ id: string; title: string }[]>([]);
  const [orderVersion, setOrderVersion] = useState(0);
  const [cartOpen, setCartOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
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
  const keyboardOpen = useKeyboardOpen();
  useEffect(() => { refreshCart(); refreshConvs(); }, [refreshCart, refreshConvs]);
  useEffect(() => { if (orderVersion) notif.refresh(); }, [orderVersion]);   // a just-placed/cancelled order => fresh notification
  useEffect(() => { setCartOpen(false); setMenuOpen(false); }, [view, orderId]);   // navigating closes any open sheet
  const setLanguage = async (language: Language) => { try { setUser(await api.updateMe({ language })); } catch { /* keep current */ } };
  const ask = (text: string) => { go("chat"); chat.send(text); };
  const unread = notif.data?.unread_count ?? 0;
  const cartCount = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;
  const t = (k: Key) => tr(lang, k);
  const sidebarProps = { user, view, setView: (v: View) => go(v), conversations: convs, activeId: chat.conversationId, onNew: chat.reset, onOpen: (id: string) => chat.load(id), onLogout: logout,
    onDelete: async (id: string) => { await api.deleteConversation(id); if (id === chat.conversationId) chat.reset(); refreshConvs(); } };

  return (
    <LangContext.Provider value={lang}><FavoritesContext.Provider value={favs.api}>
    <NavContext.Provider value={{ go, cartCount, openCart: () => setCartOpen(true) }}>
    <div className="flex h-dvh overflow-hidden">
      <Sidebar {...sidebarProps} notifications={notif.data}
        onOpenNotifications={() => go("orders", notif.data?.latest?.order_id ?? null)} />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {view === "chat" && (
          <header className="flex shrink-0 items-center gap-1 border-b border-slate-100 bg-white px-2 py-1.5 lg:hidden">
            <button onClick={() => setMenuOpen(true)} aria-label={t("openMenu")} data-testid="open-history" className="flex h-11 w-11 items-center justify-center rounded-xl text-slate-600 hover:bg-slate-50 md:hidden"><Menu className="h-5 w-5" /></button>
            <button onClick={() => go("chat")} aria-label={t("backHome")} className="flex h-11 min-w-0 flex-1 items-center gap-2 px-1 text-left text-lg font-extrabold md:hidden">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-brand-500 text-white"><Zap className="h-4 w-4" /></span><span className="truncate">Twiggy <span className="text-brand-500">Genie</span></span></button>
            <div className="hidden min-w-0 flex-1 px-2 text-lg font-extrabold md:block">Genie</div>
            <CartButton />
          </header>)}
        <main className="min-h-0 flex-1 overflow-hidden">
          {view === "chat" && <ChatPage chat={chat} voice={voice} language={user.language ?? "en"} onLanguage={setLanguage} />}
          {view === "orders" && <OrdersPage version={orderVersion} notifications={notif.data} onRead={(id) => notif.markRead(id)} orderId={orderId} onSelect={(id) => go("orders", id)} />}
          {view === "notifications" && <NotificationsPage data={notif.data} onOpenOrder={(id) => go("orders", id)} onMarkAllRead={() => notif.markRead()} />}
          {view === "favorites" && <FavoritesPage data={favs.data} onAsk={ask} />}
          {view === "profile" && <ProfilePage user={user} onSaved={(u) => { setUser(u); refreshCart(); }} />}
        </main>
        {!keyboardOpen && <MobileNav view={view} go={go} unread={unread} />}
      </div>
      <div className="hidden w-80 shrink-0 lg:block"><CartPanel cart={cart} refresh={refreshCart} /></div>
      <Sheet open={cartOpen} onClose={() => setCartOpen(false)} side="right" title={t("openCart")} closeLabel={t("closeCart")} className="lg:hidden"><div className="h-full"><CartPanel cart={cart} refresh={refreshCart} /></div></Sheet>
      <Sheet open={menuOpen} onClose={() => setMenuOpen(false)} side="left" title={t("openMenu")} closeLabel={t("closePanel")} className="md:hidden">
        <Sidebar {...sidebarProps} variant="drawer" onNavigate={() => setMenuOpen(false)} />
      </Sheet>
    </div>
    </NavContext.Provider></FavoritesContext.Provider></LangContext.Provider>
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
