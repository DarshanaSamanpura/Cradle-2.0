import { Navigate, Route, Routes } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "./lib/api";
import { useAuth } from "./store/auth";
import { SeatGate } from "./components/SeatGate";
import Chat from "./pages/Chat";
import Login from "./pages/Login";
import Register from "./pages/Register";

export default function App() {
  // Health probe also tells us whether the agent is single or per-user mode.
  // The frontend renders the auth surface only when the backend asks for it.
  const health = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    retry: 1,
  });

  if (health.isLoading) {
    return <Splash text="Connecting..." />;
  }
  if (health.isError || !health.data) {
    return <Splash text="Backend unreachable. Is the agent running?" />;
  }

  const isPerUser = health.data.fabric_strategy === "per-user";

  return (
    <Routes>
      <Route
        path="/"
        element={
          isPerUser ? (
            <RequireAuth><SeatGate><Chat health={health.data} /></SeatGate></RequireAuth>
          ) : <Chat health={health.data} />
        }
      />
      <Route path="/login" element={isPerUser ? <Login /> : <Navigate to="/" replace />} />
      <Route path="/register" element={isPerUser ? <Register /> : <Navigate to="/" replace />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function Splash({ text }: { text: string }) {
  return (
    <div className="h-full flex items-center justify-center text-sm text-gray-500">
      {text}
    </div>
  );
}

function RequireAuth({ children }: { children: React.ReactElement }) {
  const token = useAuth((s) => s.token);
  if (!token) return <Navigate to="/login" replace />;
  return children;
}
