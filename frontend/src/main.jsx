import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import "./styles.css";

const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function api(path, options = {}) {
  const token = localStorage.getItem("librachat_token");
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (!(options.body instanceof FormData) && options.body) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  if (response.status === 204) return null;
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "Request failed");
  return body;
}

function Layout({ user, onLogout, children }) {
  return (
    <div className="app-shell">
      <aside>
        <NavLink to="/" className="brand">Libra<span>Chat</span></NavLink>
        <nav>
          <NavLink to="/catalog">Catalog</NavLink>
          <NavLink to="/chat">Ask the library</NavLink>
          {user?.role === "admin" && <NavLink to="/admin">Admin</NavLink>}
        </nav>
        <button className="logout" onClick={onLogout}>Sign out</button>
      </aside>
      <main>{children}</main>
    </div>
  );
}

function Login({ onLogin }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const navigate = useNavigate();
  async function submit(event) {
    event.preventDefault();
    setError("");
    try {
      const token = await api("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      await onLogin(token.access_token);
      navigate("/chat");
    } catch (err) { setError(err.message); }
  }
  return (
    <div className="auth-page">
      <form className="card auth-card" onSubmit={submit}>
        <p className="eyebrow">College library</p>
        <h1>Welcome back</h1>
        <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
        <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        {error && <p className="error">{error}</p>}
        <button type="submit">Sign in</button>
        <a href="/register">Create an account</a>
      </form>
    </div>
  );
}

function Register({ onLogin }) {
  const [form, setForm] = useState({ name: "", email: "", password: "", department: "" });
  const [error, setError] = useState("");
  const navigate = useNavigate();
  async function submit(event) {
    event.preventDefault();
    setError("");
    try {
      await api("/auth/register", { method: "POST", body: JSON.stringify(form) });
      const token = await api("/auth/login", { method: "POST", body: JSON.stringify({ email: form.email, password: form.password }) });
      await onLogin(token.access_token);
      navigate("/chat");
    } catch (err) { setError(err.message); }
  }
  function change(key, value) { setForm((current) => ({ ...current, [key]: value })); }
  return (
    <div className="auth-page">
      <form className="card auth-card" onSubmit={submit}>
        <p className="eyebrow">New library member</p>
        <h1>Create account</h1>
        <label>Name<input value={form.name} onChange={(e) => change("name", e.target.value)} required /></label>
        <label>Email<input type="email" value={form.email} onChange={(e) => change("email", e.target.value)} required /></label>
        <label>Password<input type="password" minLength="8" value={form.password} onChange={(e) => change("password", e.target.value)} required /></label>
        <label>Department<input value={form.department} onChange={(e) => change("department", e.target.value)} /></label>
        {error && <p className="error">{error}</p>}
        <button type="submit">Register</button>
        <a href="/login">Already have an account?</a>
      </form>
    </div>
  );
}

function Catalog() {
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([api("/books"), api("/resources")])
      .then(([books, resources]) => setItems([
        ...books.map((item) => ({ ...item, kind: "Book" })),
        ...resources.map((item) => ({ ...item, kind: "Resource" })),
      ]))
      .catch((err) => setError(err.message));
  }, []);
  return (
    <section>
      <header className="page-header"><div><p className="eyebrow">Library collection</p><h1>Catalog</h1></div></header>
      {error && <p className="error">{error}</p>}
      <div className="grid">{items.map((item) => (
        <article className="card item" key={item.id}>
          <span className="tag">{item.kind}</span>
          <h2>{item.title}</h2>
          <p>{item.author || item.type}</p>
          <small>{item.department || "General"} · {item.semester || "All semesters"}</small>
        </article>
      ))}</div>
    </section>
  );
}

function Chat() {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    if (!question.trim()) return;
    setBusy(true);
    setError("");
    const text = question.trim();
    setQuestion("");
    try {
      const result = await api("/chatbot/query", { method: "POST", body: JSON.stringify({ question: text }) });
      setMessages((current) => [...current, { role: "user", text }, { role: "assistant", text: result.answer, sources: result.sources }]);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return (
    <section className="chat-layout">
      <header className="page-header"><div><p className="eyebrow">AI librarian</p><h1>Ask LibraChat</h1></div></header>
      <div className="conversation">
        {messages.map((message, index) => (
          <article className={`bubble ${message.role}`} key={index}>
            <p>{message.text}</p>
            {message.sources?.length > 0 && <small>Sources: {message.sources.map((source) => source.title).join(", ")}</small>}
          </article>
        ))}
        {busy && <article className="bubble assistant"><p>Searching library materials…</p></article>}
      </div>
      {error && <p className="error">{error}</p>}
      <form className="chat-input" onSubmit={submit}>
        <input aria-label="Question" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask about books, syllabi, or resources…" />
        <button disabled={busy} type="submit">Send</button>
      </form>
    </section>
  );
}

function Admin() {
  const [form, setForm] = useState({ title: "", department: "", semester: "", type: "book" });
  const [file, setFile] = useState(null);
  const [status, setStatus] = useState("");
  async function submit(event) {
    event.preventDefault();
    if (!file) { setStatus("Choose a PDF."); return; }
    const body = new FormData();
    Object.entries(form).forEach(([key, value]) => body.set(key, value));
    body.set("file", file);
    try {
      await api("/resources/upload", { method: "POST", body });
      setStatus("PDF uploaded and indexed.");
      setFile(null);
    } catch (err) { setStatus(err.message); }
  }
  function change(key, value) { setForm((current) => ({ ...current, [key]: value })); }
  return (
    <section>
      <header className="page-header"><div><p className="eyebrow">Administration</p><h1>Upload resource</h1></div></header>
      <form className="card admin-form" onSubmit={submit}>
        <label>Title<input value={form.title} onChange={(e) => change("title", e.target.value)} required /></label>
        <label>Department<input value={form.department} onChange={(e) => change("department", e.target.value)} required /></label>
        <label>Semester<input value={form.semester} onChange={(e) => change("semester", e.target.value)} required /></label>
        <label>Type<select value={form.type} onChange={(e) => change("type", e.target.value)}><option value="book">Book</option><option value="syllabus">Syllabus</option><option value="reference">Reference</option><option value="guideline">Guideline</option></select></label>
        <label>PDF<input type="file" accept="application/pdf" onChange={(e) => setFile(e.target.files[0])} required /></label>
        {status && <p className="status">{status}</p>}
        <button type="submit">Upload and index</button>
      </form>
    </section>
  );
}

function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const token = localStorage.getItem("librachat_token");
    if (!token) { setLoading(false); return; }
    api("/auth/me").then(setUser).catch(() => localStorage.removeItem("librachat_token")).finally(() => setLoading(false));
  }, []);
  async function login(token) {
    localStorage.setItem("librachat_token", token);
    setUser(await api("/auth/me"));
  }
  function logout() { localStorage.removeItem("librachat_token"); setUser(null); }
  if (loading) return <div className="loading">Loading library…</div>;
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={user ? <Navigate to="/chat" /> : <Login onLogin={login} />} />
        <Route path="/register" element={user ? <Navigate to="/chat" /> : <Register onLogin={login} />} />
        <Route path="/*" element={user ? (
          <Layout user={user} onLogout={logout}>
            <Routes>
              <Route path="/" element={<Navigate to="/chat" />} />
              <Route path="/catalog" element={<Catalog />} />
              <Route path="/chat" element={<Chat />} />
              <Route path="/admin" element={user.role === "admin" ? <Admin /> : <Navigate to="/chat" />} />
            </Routes>
          </Layout>
        ) : <Navigate to="/login" />} />
      </Routes>
    </BrowserRouter>
  );
}

createRoot(document.getElementById("root")).render(<React.StrictMode><App /></React.StrictMode>);
