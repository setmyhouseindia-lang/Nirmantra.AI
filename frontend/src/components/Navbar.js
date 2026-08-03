import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { ShieldCheck, LogOut } from "lucide-react";

export default function Navbar() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <header className="backdrop-blur-xl bg-white/80 border-b border-slate-200/60 z-50 sticky top-0">
      <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
        <Link to={user ? "/dashboard" : "/"} className="flex items-center gap-2" data-testid="navbar-logo">
          <div className="h-8 w-8 bg-[#C25E30] flex items-center justify-center">
            <ShieldCheck className="h-5 w-5 text-white" strokeWidth={1.75} />
          </div>
          <span className="font-display font-extrabold text-lg tracking-tight text-slate-900">BuildGuard</span>
        </Link>
        {user && (
          <div className="flex items-center gap-4">
            <button onClick={() => navigate("/dashboard")} data-testid="navbar-dashboard-link"
              className="text-sm font-medium text-slate-600 hover:text-[#C25E30] transition-colors hidden sm:block">
              Dashboard
            </button>
            <div className="flex items-center gap-2">
              {user.picture && <img src={user.picture} alt="" className="h-8 w-8 rounded-full border border-slate-200" />}
              <span className="text-sm font-medium text-slate-700 hidden md:block">{user.name}</span>
            </div>
            <Button variant="ghost" size="sm" onClick={logout} data-testid="logout-button"
              className="text-slate-500 hover:text-[#C25E30]">
              <LogOut className="h-4 w-4" strokeWidth={1.75} />
            </Button>
          </div>
        )}
      </div>
    </header>
  );
}
