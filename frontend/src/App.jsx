import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Bot,
  Brain,
  ChevronDown,
  ChevronRight,
  Clock,
  LogOut,
  MessageSquarePlus,
  Minus,
  Package,
  Plus,
  Search,
  Send,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  Sparkles,
  Trash2,
  User as UserIcon,
  Wrench,
} from 'lucide-react';
import AuthScreen from './components/AuthScreen';
import SearchableDropdown from './components/SearchableDropdown';
import { api, authStorage } from './services/api';

const QUICK_PROMPTS = [
  'Show me iPhones under $1,000',
  'Compare MacBook Air and MacBook Pro',
  "What's in my cart?",
  'Place an order for my cart',
];

export default function App() {
  const [activeUser, setActiveUser] = useState(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [liveSteps, setLiveSteps] = useState([]);
  const [liveThought, setLiveThought] = useState('');
  const [liveContent, setLiveContent] = useState('');
  const [expandedThinking, setExpandedThinking] = useState({});

  const [cart, setCart] = useState({ items: [], subtotal: 0, item_count: 0 });
  const [orders, setOrders] = useState([]);
  const [products, setProducts] = useState([]);

  const [mainTab, setMainTab] = useState('catalog'); // catalog | cart | orders
  const [selectedCategory, setSelectedCategory] = useState('All');
  const [searchQuery, setSearchQuery] = useState('');
  const [uiNotice, setUiNotice] = useState(null);

  const messagesEndRef = useRef(null);

  useEffect(() => {
    const init = async () => {
      try {
        const pList = await api.getProducts();
        setProducts(pList);
        if (authStorage.getToken()) {
          const me = await api.getMe();
          setActiveUser(me);
        }
      } catch {
        authStorage.clearToken();
        setActiveUser(null);
      } finally {
        setAuthChecking(false);
      }
    };
    init();
  }, []);

  const refreshUserState = async (userId, options = {}) => {
    if (!userId) return [];
    try {
      const [userCart, userOrders, userSessions, latestProducts] = await Promise.all([
        options.skipCart ? Promise.resolve(null) : api.getUserCart(userId),
        api.getUserOrders(userId),
        api.getSessions(userId),
        api.getProducts(),
      ]);
      if (userCart) setCart(userCart);
      setOrders(userOrders);
      setSessions(userSessions);
      setProducts(latestProducts);
      return userSessions;
    } catch (e) {
      console.error(e);
      return [];
    }
  };

  useEffect(() => {
    if (!activeUser) return;
    setActiveSessionId(null);
    setMessages([]);
    refreshUserState(activeUser.id).then((userSessions) => {
      if (userSessions && userSessions.length > 0) {
        setActiveSessionId(userSessions[0].id);
      }
    });
  }, [activeUser]);

  useEffect(() => {
    if (!activeUser || !activeSessionId) {
      setMessages([]);
      return;
    }
    api
      .getSessionMessages(activeSessionId, activeUser.id)
      .then(setMessages)
      .catch(console.error);
  }, [activeSessionId, activeUser]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const sessionOptions = useMemo(
    () =>
      sessions.map((s) => ({
        value: s.id,
        label: s.title,
      })),
    [sessions]
  );

  const categories = useMemo(() => {
    const cats = Array.from(new Set(products.map((p) => p.category)));
    return ['All', ...cats];
  }, [products]);

  const filteredProducts = useMemo(() => {
    return products.filter((p) => {
      const matchesCat = selectedCategory === 'All' || p.category === selectedCategory;
      const q = searchQuery.trim().toLowerCase();
      const matchesQuery =
        !q ||
        p.name.toLowerCase().includes(q) ||
        p.description.toLowerCase().includes(q) ||
        p.sku.toLowerCase().includes(q);
      return matchesCat && matchesQuery;
    });
  }, [products, selectedCategory, searchQuery]);

  const handleLogout = () => {
    authStorage.clearToken();
    setActiveUser(null);
    setSessions([]);
    setActiveSessionId(null);
    setMessages([]);
    setCart({ items: [], subtotal: 0, item_count: 0 });
    setOrders([]);
  };

  if (authChecking) {
    return (
      <div className="flex h-screen items-center justify-center bg-slate-100 text-sm text-slate-500">
        Loading ShopMate Store...
      </div>
    );
  }

  if (!activeUser) {
    return <AuthScreen onAuthenticated={(user) => setActiveUser(user)} />;
  }

  const showNotice = (text, duration = 3000) => {
    setUiNotice(text);
    setTimeout(() => setUiNotice(null), duration);
  };

  const handleDirectAddToCart = async (product) => {
    if (!activeUser) return;
    try {
      await api.addToCart(activeUser.id, product.id, 1);
      await refreshUserState(activeUser.id);
      showNotice(`Added "${product.name}" to your cart`);
    } catch (err) {
      showNotice(`Error: ${err.message}`, 3500);
    }
  };

  const handleDirectUpdateQty = async (productId, nextQty) => {
    if (!activeUser) return;
    try {
      await api.updateCartItem(activeUser.id, productId, nextQty);
      await refreshUserState(activeUser.id);
    } catch (err) {
      showNotice(`Error: ${err.message}`, 3500);
    }
  };

  const handleDirectPlaceOrder = async () => {
    if (!activeUser || cart.items.length === 0) return;
    try {
      const res = await api.placeOrder(activeUser.id);
      await refreshUserState(activeUser.id);
      setMainTab('orders');
      showNotice(`Order ${res.order_number} placed ($${res.total_amount.toFixed(2)})`, 4000);
    } catch (err) {
      showNotice(`Error: ${err.message}`, 3500);
    }
  };

  const handleNewSession = async () => {
    if (!activeUser) return;
    const created = await api.createSession(activeUser.id);
    setSessions((prev) => [created, ...prev]);
    setActiveSessionId(created.id);
    setMessages([]);
  };

  const handleSend = async (textOverride = null) => {
    const text = (textOverride ?? input).trim();
    if (!text || !activeUser || sending) return;

    if (!textOverride) setInput('');
    const tempUserMsg = {
      id: `temp-${Date.now()}`,
      role: 'user',
      content: text,
    };
    setMessages((prev) => [...prev, tempUserMsg]);
    setLiveSteps([]);
    setLiveThought('');
    setLiveContent('');
    setSending(true);

    const recentHistory = messages
      .filter((m) => (m.role === 'user' || m.role === 'assistant') && m.content && !m.blocked)
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.content }));

    try {
      const res = await api.sendMessageStream(
        activeUser.id,
        activeSessionId,
        text,
        {
          onStep: (step) => setLiveSteps((prev) => [...prev, step]),
          onThoughtDelta: (delta) => setLiveThought((prev) => prev + delta),
          onContentDelta: (delta) => setLiveContent((prev) => prev + delta),
        },
        recentHistory
      );
      if (res && !activeSessionId && res.session_id) {
        setActiveSessionId(res.session_id);
      }
      if (res) {
        if (res.cart) {
          setCart(res.cart);
        }
        setMessages((prev) => [
          ...prev,
          {
            id: `assistant-${Date.now()}`,
            role: 'assistant',
            content: res.reply,
            tools_used: res.tools_used || [],
            thinking_steps: res.thinking_steps || [],
            blocked: res.blocked,
          },
        ]);
      }
      await refreshUserState(activeUser.id, { skipCart: Boolean(res?.cart) });
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          role: 'assistant',
          content: `Error: ${err.message}`,
          blocked: true,
        },
      ]);
    } finally {
      setSending(false);
      setLiveSteps([]);
      setLiveThought('');
      setLiveContent('');
    }
  };

  return (
    <div className="flex h-screen w-full flex-col overflow-hidden bg-slate-100">
      {/* Top Navigation Bar */}
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3 shadow-sm">
        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white shadow-sm">
              <svg
                viewBox="0 0 24 24"
                fill="currentColor"
                className="h-5 w-5"
                aria-hidden="true"
              >
                <path d="M18.71 19.5c-.83 1.24-1.71 2.45-3.05 2.47-1.34.03-1.77-.79-3.29-.79-1.53 0-2 .77-3.27.82-1.31.05-2.3-1.32-3.14-2.53C4.25 17 2.94 12.45 4.7 9.39c.87-1.52 2.43-2.48 4.12-2.51 1.28-.02 2.5.87 3.29.87.78 0 2.26-1.07 3.81-.91.65.03 2.47.26 3.64 1.98-.09.06-2.17 1.28-2.15 3.81.03 3.02 2.65 4.03 2.68 4.04-.03.07-.42 1.44-1.38 2.83M15.96 6.32c.67-.81 1.12-1.94 1-3.07-.96.04-2.13.64-2.82 1.45-.61.71-1.15 1.86-1.01 2.96 1.07.08 2.16-.53 2.83-1.34z" />
              </svg>
            </div>
            <h1 className="text-base font-bold tracking-tight text-slate-900">Apple Store</h1>
          </div>

          {/* Store Navigation Tabs */}
          <nav className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
            <button
              onClick={() => setMainTab('catalog')}
              className={`flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                mainTab === 'catalog'
                  ? 'bg-white text-blue-600 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <ShoppingBag className="h-3.5 w-3.5" /> Catalog
            </button>
            <button
              onClick={() => setMainTab('cart')}
              className={`flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                mainTab === 'cart'
                  ? 'bg-white text-blue-600 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <ShoppingCart className="h-3.5 w-3.5" /> Cart ({cart.item_count})
              {cart.subtotal > 0 && (
                <span className="ml-0.5 text-emerald-600">${cart.subtotal.toFixed(2)}</span>
              )}
            </button>
            <button
              onClick={() => setMainTab('orders')}
              className={`flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                mainTab === 'orders'
                  ? 'bg-white text-blue-600 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Package className="h-3.5 w-3.5" /> Orders ({orders.length})
            </button>
          </nav>
        </div>

        {/* Authenticated User Badge & Sign Out in Top Nav */}
        <div className="flex items-center gap-3">
          {uiNotice && (
            <div className="hidden rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-800 md:block">
              {uiNotice}
            </div>
          )}
          <div className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5">
            <UserIcon className="h-4 w-4 text-blue-600" />
            <div className="flex flex-col">
              <span className="text-xs font-semibold text-slate-800 leading-tight">
                {activeUser.full_name}
              </span>
              <span className="text-[10px] text-slate-400 leading-none">
                {activeUser.email}
              </span>
            </div>
          </div>
          <button
            onClick={handleLogout}
            title="Sign Out"
            className="flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
          >
            <LogOut className="h-3.5 w-3.5" /> Sign Out
          </button>
        </div>
      </header>

      {/* Body: Main Store Screen (Left) + AI Chat Panel (Right) */}
      <div className="flex flex-1 overflow-hidden">
        {/* Main Store Interaction Screen */}
        <main className="flex-1 overflow-y-auto p-6">
          {mainTab === 'catalog' && (
            <div className="mx-auto max-w-5xl space-y-5">
              {/* Search & Category Filter */}
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  {categories.map((cat) => (
                    <button
                      key={cat}
                      onClick={() => setSelectedCategory(cat)}
                      className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                        selectedCategory === cat
                          ? 'bg-blue-600 text-white shadow-sm'
                          : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      {cat}
                    </button>
                  ))}
                </div>
                <div className="relative w-64">
                  <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search products or SKU..."
                    className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-xs focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              {/* Product Grid */}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {filteredProducts.map((p) => (
                  <div
                    key={p.id}
                    className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:shadow-md"
                  >
                    <div>
                      <div className="mb-3 h-36 w-full overflow-hidden rounded-xl bg-slate-50">
                        {p.image_url ? (
                          <img
                            src={p.image_url}
                            alt={p.name}
                            className="h-full w-full object-contain p-2"
                          />
                        ) : (
                          <div className="flex h-full items-center justify-center text-slate-400">
                            <ShoppingBag className="h-8 w-8" />
                          </div>
                        )}
                      </div>
                      <div className="flex items-center justify-between text-[11px] font-medium text-slate-400">
                        <span>{p.category}</span>
                        <span className="font-mono">{p.sku}</span>
                      </div>
                      <h3 className="mt-1 text-sm font-bold text-slate-900">{p.name}</h3>
                      <p className="mt-1 line-clamp-2 text-xs text-slate-500">{p.description}</p>
                    </div>

                    <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
                      <div>
                        <div className="text-base font-bold text-slate-900">
                          ${p.price.toFixed(2)}
                        </div>
                        <div
                          className={`text-[11px] font-medium ${
                            p.stock_quantity > 0 ? 'text-emerald-600' : 'text-rose-600'
                          }`}
                        >
                          {p.stock_quantity > 0
                            ? `${p.stock_quantity} in stock`
                            : 'Out of stock'}
                        </div>
                      </div>
                      <button
                        onClick={() => handleDirectAddToCart(p)}
                        disabled={p.stock_quantity <= 0}
                        className="flex items-center gap-1 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-blue-700 disabled:opacity-50"
                      >
                        <Plus className="h-3.5 w-3.5" /> Add to Cart
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {mainTab === 'cart' && (
            <div className="mx-auto max-w-3xl rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="mb-4 flex items-center justify-between border-b border-slate-100 pb-4">
                <h2 className="text-lg font-bold text-slate-900">Shopping Cart</h2>
                <span className="text-xs font-medium text-slate-500">
                  {cart.item_count} item(s)
                </span>
              </div>

              {cart.items.length === 0 ? (
                <div className="py-12 text-center">
                  <ShoppingCart className="mx-auto mb-3 h-10 w-10 text-slate-300" />
                  <p className="text-sm text-slate-500">Your cart is empty.</p>
                  <button
                    onClick={() => setMainTab('catalog')}
                    className="mt-4 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                  >
                    Browse Catalog
                  </button>
                </div>
              ) : (
                <div className="space-y-4">
                  {cart.items.map((item) => (
                    <div
                      key={item.id}
                      className="flex items-center justify-between rounded-xl border border-slate-200 p-4"
                    >
                      <div>
                        <div className="text-sm font-bold text-slate-900">{item.name}</div>
                        <div className="text-xs text-slate-500">
                          SKU: {item.sku} · ${item.unit_price.toFixed(2)} each
                        </div>
                      </div>

                      <div className="flex items-center gap-4">
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() =>
                              handleDirectUpdateQty(item.product_id, item.quantity - 1)
                            }
                            className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 hover:bg-slate-100"
                          >
                            <Minus className="h-3.5 w-3.5" />
                          </button>
                          <span className="w-6 text-center text-sm font-semibold">
                            {item.quantity}
                          </span>
                          <button
                            onClick={() =>
                              handleDirectUpdateQty(item.product_id, item.quantity + 1)
                            }
                            className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 hover:bg-slate-100"
                          >
                            <Plus className="h-3.5 w-3.5" />
                          </button>
                        </div>

                        <div className="w-20 text-right text-sm font-bold text-slate-900">
                          ${item.line_total.toFixed(2)}
                        </div>

                        <button
                          onClick={() => handleDirectUpdateQty(item.product_id, 0)}
                          className="text-slate-400 hover:text-rose-600"
                          title="Remove item"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  ))}

                  <div className="flex items-center justify-between border-t border-slate-200 pt-4">
                    <div>
                      <div className="text-xs text-slate-500">Order Total</div>
                      <div className="text-2xl font-bold text-slate-900">
                        ${cart.subtotal.toFixed(2)}
                      </div>
                    </div>
                    <button
                      onClick={handleDirectPlaceOrder}
                      className="rounded-xl bg-slate-900 px-6 py-3 text-sm font-semibold text-white transition hover:bg-slate-800"
                    >
                      Place Order
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {mainTab === 'orders' && (
            <div className="mx-auto max-w-3xl space-y-4">
              <h2 className="text-lg font-bold text-slate-900">Order History</h2>
              {orders.length === 0 ? (
                <div className="rounded-2xl border border-slate-200 bg-white p-12 text-center text-sm text-slate-500">
                  No orders placed yet.
                </div>
              ) : (
                orders.map((o) => (
                  <div
                    key={o.id}
                    className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
                  >
                    <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                      <div>
                        <span className="text-sm font-bold text-slate-900">{o.order_number}</span>
                        <span className="ml-2 text-xs text-slate-400">
                          {new Date(o.created_at).toLocaleString()}
                        </span>
                      </div>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                          o.status === 'cancelled'
                            ? 'bg-rose-100 text-rose-700'
                            : 'bg-emerald-100 text-emerald-700'
                        }`}
                      >
                        {o.status}
                      </span>
                    </div>

                    <div className="mt-3 space-y-1.5 text-xs text-slate-600">
                      {o.items.map((i, idx) => (
                        <div key={idx} className="flex justify-between">
                          <span>
                            {i.quantity}x {i.name} ({i.sku})
                          </span>
                          <span className="font-medium">
                            ${(i.unit_price * i.quantity).toFixed(2)}
                          </span>
                        </div>
                      ))}
                    </div>

                    <div className="mt-3 flex justify-between border-t border-slate-100 pt-3 text-sm font-bold text-slate-900">
                      <span>Total ({o.payment_status})</span>
                      <span>${o.total_amount.toFixed(2)}</span>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}
        </main>

        {/* Right Side: On-Demand AI Chat Assistant */}
        <aside className="flex w-[460px] lg:w-[500px] xl:w-[540px] shrink-0 flex-col border-l border-slate-200 bg-white">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-blue-100 text-blue-600">
                <Sparkles className="h-4 w-4" />
              </div>
              <div>
                <div className="text-xs font-bold text-slate-900">Apple Store Specialist</div>
                <div className="flex items-center gap-1 text-[10px] text-emerald-600">
                  <ShieldCheck className="h-3 w-3" /> MCP & Guardrails Active
                </div>
              </div>
            </div>

            <div className="flex items-center gap-1.5">
              <SearchableDropdown
                options={sessionOptions}
                value={activeSessionId || ''}
                onChange={(val) => setActiveSessionId(val || null)}
                placeholder="New Session"
                searchPlaceholder="Search chat history..."
                emptyText="No matching sessions"
                icon={Clock}
                iconOnly
                title="Chat History"
                menuWidthClass="w-72"
              />

              <button
                onClick={handleNewSession}
                title="New Chat Session"
                className="rounded-lg bg-blue-50 p-1.5 text-blue-600 hover:bg-blue-100"
              >
                <MessageSquarePlus className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Chat Messages */}
          <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50 p-4">
            {messages.length === 0 && (
              <div className="mt-8 text-center">
                <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-2xl bg-blue-100 text-blue-600">
                  <Bot className="h-5 w-5" />
                </div>
                <h3 className="text-sm font-semibold text-slate-800">
                  Hi {activeUser?.full_name?.split(' ')[0] || 'there'}!
                </h3>
                <p className="mt-1 px-4 text-xs text-slate-500">
                  Shop using the store on the left, or ask me anytime to search products, checkout
                  your cart, or track orders.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-1.5">
                  {QUICK_PROMPTS.map((qp) => (
                    <button
                      key={qp}
                      onClick={() => handleSend(qp)}
                      className="rounded-full border border-slate-200 bg-white px-3 py-1 text-[11px] font-medium text-slate-700 shadow-sm hover:border-blue-300 hover:text-blue-700"
                    >
                      {qp}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((m) => (
              <div
                key={m.id}
                className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-xs shadow-sm ${
                    m.role === 'user'
                      ? 'bg-blue-600 text-white'
                      : m.blocked
                      ? 'border border-amber-200 bg-amber-50 text-amber-900'
                      : 'border border-slate-200 bg-white text-slate-800'
                  }`}
                >
                  {m.role === 'user' ? (
                    <p className="whitespace-pre-wrap">{m.content}</p>
                  ) : (
                    <>
                      {m.thinking_steps && m.thinking_steps.length > 0 && (
                        <div className="mb-2 rounded-xl border border-slate-200 bg-slate-50/80">
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedThinking((prev) => ({
                                ...prev,
                                [m.id]: !prev[m.id],
                              }))
                            }
                            className="flex w-full items-center justify-between px-2.5 py-1.5 text-[11px] font-semibold text-slate-600 hover:text-slate-900"
                          >
                            <span className="flex items-center gap-1.5">
                              <Brain className="h-3.5 w-3.5 text-blue-500" />
                              Thinking Process ({m.thinking_steps.length} steps)
                            </span>
                            {expandedThinking[m.id] ? (
                              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                            )}
                          </button>
                          {expandedThinking[m.id] && (
                            <div className="space-y-1.5 border-t border-slate-200 px-2.5 py-2 text-[11px] text-slate-600">
                              {m.thinking_steps.map((st, idx) => (
                                <div key={idx} className="flex items-start gap-2">
                                  <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-400" />
                                  <div className="min-w-0">
                                    <div className="font-semibold text-slate-700">{st.title}</div>
                                    {st.detail && (
                                      <div className="break-words text-[10px] text-slate-500">
                                        {st.detail}
                                      </div>
                                    )}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                      <div className="prose-chat overflow-x-auto">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>
                          {m.content || ''}
                        </ReactMarkdown>
                      </div>
                    </>
                  )}

                  {m.tools_used && m.tools_used.length > 0 && (
                    <div className="mt-2 flex flex-wrap items-center gap-1 border-t border-slate-100 pt-1.5">
                      <Wrench className="h-3 w-3 text-slate-400" />
                      {m.tools_used.map((t) => (
                        <span
                          key={t}
                          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600"
                        >
                          mcp:{t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}

            {sending && (
              <div className="flex justify-start">
                <div className="w-[88%] rounded-2xl border border-blue-200 bg-white px-3.5 py-2.5 text-xs shadow-sm space-y-2">
                  <div className="flex items-center gap-1.5 font-semibold text-blue-700">
                    <Brain className="h-3.5 w-3.5 animate-pulse" />
                    Thinking...
                  </div>

                  {liveThought && (
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-600 whitespace-pre-wrap leading-relaxed">
                      {liveThought}
                    </div>
                  )}

                  {liveSteps.length > 0 && (
                    <div className="space-y-1 text-[11px] text-slate-600">
                      {liveSteps.map((st, idx) => (
                        <div key={idx} className="flex items-start gap-2">
                          <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />
                          <div className="min-w-0">
                            <span className="font-medium text-slate-700">{st.title}</span>
                            {st.detail && (
                              <span className="ml-1 text-[10px] text-slate-500">
                                — {st.detail}
                              </span>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {liveContent && (
                    <div className="prose-chat overflow-x-auto border-t border-slate-100 pt-2 text-slate-800">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {liveContent}
                      </ReactMarkdown>
                    </div>
                  )}
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Chat Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="border-t border-slate-200 bg-white p-3"
          >
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask assistant to order cart, search..."
                className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2 text-xs focus:border-blue-500 focus:outline-none"
                disabled={sending}
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                className="flex items-center gap-1 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-blue-700 disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </form>
        </aside>
      </div>
    </div>
  );
}
