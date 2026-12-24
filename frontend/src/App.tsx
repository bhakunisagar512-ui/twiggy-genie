import { useCallback, useEffect, useState } from "react";
import { Sidebar, type View } from "@/components/Sidebar";
import { CartPanel } from "@/features/cart/CartPanel";
import { ChatPage } from "@/features/chat/ChatPage";
import { OrdersPage } from "@/features/orders/OrdersPage";
import { ProfilePage } from "@/features/profile/ProfilePage";
import { useChat } from "@/hooks/useChat";
import { Auth } from "@/pages/Auth";
import { Landing } from "@/pages/Landing";
import { api, getToken, setToken } from "@/services/api";
import type { Cart, User } from "@/types";

function Shell({ user, setUser, logout }: { user: User; setUser: (u: User) => void; logout: () => void }) {
  const [view, setView] = useState<View>("chat");
  const [cart, setCart] = useState<Cart | null>(null);
  const [convs, setConvs] = useState<{ id: string; title: string }[]>([]);
  const [orderVersion, setOrderVersion] = useState(0);
  const refreshCart = useCallback(() => { api.cart().then(setCart).catch(() => {}); }, []);
  const refreshConvs = useCallback(() => { api.conversations().then(setConvs).catch(() => {}); }, []);
  const onOrder = useCallback(() => setOrderVersion((v) => v + 1), []);
  const chat = useChat(refreshCart, onOrder, refreshConvs);
  useEffect(() => { refreshCart(); refreshConvs(); }, [refreshCart, refreshConvs]);

  return (
    <div className="flex h-screen">
      <Sidebar user={user} view={view} setView={setView} conversations={convs} activeId={chat.conversationId}
        onNew={chat.reset} onOpen={(id) => chat.load(id)} onLogout={logout}
        onDelete={async (id) => { await api.deleteConversation(id); if (id === chat.conversationId) chat.reset(); refreshConvs(); }} />
      <main className="min-w-0 flex-1">
        {view === "chat" && <ChatPage chat={chat} />}
        {view === "orders" && <OrdersPage version={orderVersion} />}
        {view === "profile" && <ProfilePage user={user} onSaved={(u) => { setUser(u); refreshCart(); }} />}
      </main>
      <div className="hidden w-80 shrink-0 lg:block"><CartPanel cart={cart} refresh={refreshCart} /></div>
    </div>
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
