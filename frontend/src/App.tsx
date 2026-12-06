import { useEffect, useState } from "react";
import { getStoredToken, sahulatApi, setStoredToken } from "./api/sahulatApi";
import type { HealthResponse, UserProfile } from "./api/types";
import { BookingsSection } from "./components/BookingsSection";
import { CategoriesSection } from "./components/CategoriesSection";
import { ConciergeSection } from "./components/ConciergeSection";
import { ExploreServicesSection } from "./components/ExploreServicesSection";
import { Footer } from "./components/Footer";
import { HeroSection } from "./components/HeroSection";
import { LoginPage } from "./components/LoginPage";
import { Navbar } from "./components/Navbar";
import { RegisterPage } from "./components/RegisterPage";
import { SupportWalletSection } from "./components/SupportWalletSection";

type RouteView = "home" | "login" | "register";

function pathToView(pathname: string): RouteView {
  if (pathname === "/login") return "login";
  if (pathname === "/register") return "register";
  return "home";
}

export function App() {
  const [view, setView] = useState<RouteView>(() => pathToView(window.location.pathname));
  const [activeSection, setActiveSection] = useState("home");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authChecked, setAuthChecked] = useState(false);

  const [selectedCategory, setSelectedCategory] = useState("All");
  const [externalPrompt, setExternalPrompt] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    const onPopState = () => setView(pathToView(window.location.pathname));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    sahulatApi
      .getHealth()
      .then((res) => {
        setHealth(res);
        setHealthError(false);
      })
      .catch(() => setHealthError(true));

    const token = getStoredToken();
    if (!token) {
      setAuthChecked(true);
      return;
    }
    sahulatApi
      .getMe()
      .then((profile) => setUser(profile))
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  const navigateView = (next: RouteView, sectionId?: string) => {
    const targetPath = next === "home" ? "/" : `/${next}`;
    if (window.location.pathname !== targetPath) {
      window.history.pushState({}, "", targetPath);
    }
    setView(next);
    if (next === "home" && sectionId) {
      setActiveSection(sectionId);
      setTimeout(() => {
        document.getElementById(sectionId)?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 60);
    } else {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  };

  const handleLogout = async () => {
    try {
      await sahulatApi.logout();
    } catch {
      // proceed clearing local session even if server already expired it
    }
    setStoredToken(null);
    setUser(null);
    setRefreshTick((t) => t + 1);
    navigateView("login");
  };

  const handleAuthSuccess = (profile: UserProfile) => {
    setUser(profile);
    setRefreshTick((t) => t + 1);
    navigateView("home", "assistant");
  };

  const handleExploreCategory = (cat?: string) => {
    if (cat) setSelectedCategory(cat);
    navigateView("home", "explore");
  };

  const handleTriggerChatPrompt = (prompt: string) => {
    setExternalPrompt(prompt);
    navigateView("home", "assistant");
  };

  return (
    <div>
      <Navbar
        activeSection={activeSection}
        user={user}
        onLogout={handleLogout}
        onGoLogin={() => navigateView("login")}
        onGoRegister={() => navigateView("register")}
        onNavigate={(id) => navigateView("home", id)}
      />

      {!authChecked ? (
        <main style={{ minHeight: "70vh", display: "grid", placeItems: "center" }}>
          <div className="orbital-loader">
            <span className="orbital-loader-ring" />
            <span style={{ color: "var(--color-text-muted)", fontSize: "0.9rem" }}>
              Preparing Sahulat...
            </span>
          </div>
        </main>
      ) : view === "login" ? (
        <LoginPage
          onSuccess={handleAuthSuccess}
          onGoRegister={() => navigateView("register")}
          onGoHome={() => navigateView("home")}
        />
      ) : view === "register" ? (
        <RegisterPage
          onSuccess={handleAuthSuccess}
          onGoLogin={() => navigateView("login")}
          onGoHome={() => navigateView("home")}
        />
      ) : (
        <>
          <main>
            <HeroSection
              onStartConversation={() => navigateView("home", "assistant")}
              onQuickAsk={handleTriggerChatPrompt}
              onExploreServices={handleExploreCategory}
              onJumpSupport={() => navigateView("home", "support")}
            />

            <CategoriesSection
              onSelectHome={() => handleExploreCategory("Home Services")}
              onSelectHealth={() => handleExploreCategory("Health")}
              onSelectPolicy={() => navigateView("home", "support")}
            />

            <ConciergeSection
              user={user}
              externalPrompt={externalPrompt}
              onConsumeExternalPrompt={() => setExternalPrompt(null)}
              onMutationSuccess={() => setRefreshTick((t) => t + 1)}
              onGoLogin={() => navigateView("login")}
            />

            <ExploreServicesSection
              selectedCategory={selectedCategory}
              onChangeCategory={setSelectedCategory}
              onTriggerChatPrompt={handleTriggerChatPrompt}
            />

            <BookingsSection
              user={user}
              refreshTick={refreshTick}
              onMutationSuccess={() => setRefreshTick((t) => t + 1)}
              onGoLogin={() => navigateView("login")}
              onGoRegister={() => navigateView("register")}
            />

            <SupportWalletSection
              user={user}
              refreshTick={refreshTick}
              onTriggerChatPrompt={handleTriggerChatPrompt}
              onGoLogin={() => navigateView("login")}
            />
          </main>

          <Footer health={health} healthError={healthError} />
        </>
      )}
    </div>
  );
}

export default App;
