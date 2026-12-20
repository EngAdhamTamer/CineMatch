import { Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { useAuth } from "./auth";
import { Spinner } from "./components/ui";
import AddMovie from "./pages/AddMovie";
import Browse from "./pages/Browse";
import Evaluation from "./pages/Evaluation";
import Home from "./pages/Home";
import Lab from "./pages/Lab";
import Login from "./pages/Login";
import MovieDetail from "./pages/MovieDetail";
import MyRatings from "./pages/MyRatings";
import Onboarding from "./pages/Onboarding";
import Register from "./pages/Register";
import Wizard from "./pages/Wizard";

function Nav() {
  const { user, signOut } = useAuth();
  const nav = useNavigate();
  if (!user) return null;
  return (
    <header className="nav">
      <NavLink to="/" className="logo">
        Cine<span>Match</span>
      </NavLink>
      <nav>
        <NavLink to="/" end>Home</NavLink>
        <NavLink to="/browse">Browse</NavLink>
        <NavLink to="/wizard">Movie Night Wizard</NavLink>
        <NavLink to="/ratings">My Ratings</NavLink>
        <NavLink to="/lab">Approach Lab</NavLink>
        <NavLink to="/evaluation">Evaluation</NavLink>
        {user.is_admin && <NavLink to="/admin/add-movie">Add Movie</NavLink>}
      </nav>
      <div className="nav-user">
        <span className="muted small">{user.username}</span>
        <button className="btn ghost sm" onClick={() => { signOut(); nav("/login"); }}>
          Sign out
        </button>
      </div>
    </header>
  );
}

function Private({ children }) {
  const { user, ready } = useAuth();
  if (!ready) return <Spinner />;
  return user ? children : <Navigate to="/login" replace />;
}

export default function App() {
  const { ready } = useAuth();
  if (!ready) return <Spinner text="Starting CineMatch…" />;
  return (
    <>
      <Nav />
      <main className="container">
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/" element={<Private><Home /></Private>} />
          <Route path="/onboarding" element={<Private><Onboarding /></Private>} />
          <Route path="/browse" element={<Private><Browse /></Private>} />
          <Route path="/movie/:id" element={<Private><MovieDetail /></Private>} />
          <Route path="/wizard" element={<Private><Wizard /></Private>} />
          <Route path="/ratings" element={<Private><MyRatings /></Private>} />
          <Route path="/lab" element={<Private><Lab /></Private>} />
          <Route path="/evaluation" element={<Private><Evaluation /></Private>} />
          <Route path="/admin/add-movie" element={<Private><AddMovie /></Private>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}
