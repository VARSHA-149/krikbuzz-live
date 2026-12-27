import {
  useEffect,
  useState,
  useCallback,
  useRef,
} from "react";

import "./App.css";
import Auth from "./Auth.jsx";
import { getMyProfile, logoutUser } from "./auth.js";

const API = "http://127.0.0.1:8001";

const NAVIGATION = [
  { name: "Overview", icon: "⌂" },
  { name: "Matches", icon: "🏏" },
  { name: "Predictions", icon: "🎯" },
  { name: "Leaderboard", icon: "🏆" },
  { name: "Fan Zone", icon: "💬" },
  { name: "AI Cricket Centre", icon: "✦" },
  { name: "Analytics", icon: "▥" },
  { name: "My Profile", icon: "👤" },
];

// ======================================================
// MATCH HELPERS
// ======================================================

function getMatchScore(match) {
  if (!match) return "—";

  if (
    match.team1_score !== undefined &&
    match.team1_score !== null
  ) {
    return (
      String(match.team1_score) +
      "/" +
      String(match.team1_wickets ?? 0)
    );
  }

  return match.score || match.current_score || "Score unavailable";
}

function getMatchOvers(match) {
  if (!match) return "—";
  return match.overs ?? "0.0";
}

function getMatchRuns(match) {
  return Number(match?.team1_score ?? 0);
}

function getMatchWickets(match) {
  return Number(match?.team1_wickets ?? 0);
}

// ======================================================
// CHAT MESSAGE HELPER
// ======================================================

function mergeChatMessages(existingMessages, incomingMessages) {
  const existing = Array.isArray(existingMessages)
    ? existingMessages
    : [];

  const incoming = Array.isArray(incomingMessages)
    ? incomingMessages
    : incomingMessages
      ? [incomingMessages]
      : [];

  const messageMap = new Map();

  [...existing, ...incoming].forEach((message) => {
    if (!message) return;

    const key =
      message.id !== undefined && message.id !== null
        ? String(message.id)
        : String(message.username || "Fan") +
          "-" +
          String(message.created_at || "") +
          "-" +
          String(message.text || "");

    messageMap.set(key, message);
  });

  return [...messageMap.values()].sort((a, b) => {
    const timeA = Date.parse(a.created_at || "");
    const timeB = Date.parse(b.created_at || "");

    if (
      Number.isFinite(timeA) &&
      Number.isFinite(timeB) &&
      timeA !== timeB
    ) {
      return timeA - timeB;
    }

    return Number(a.id || 0) - Number(b.id || 0);
  });
}

// ======================================================
// COMMON API ERROR MESSAGE
// ======================================================

function getErrorMessage(detail, fallback) {
  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") return item;

        const location = Array.isArray(item?.loc)
          ? item.loc.join(" → ")
          : "";

        const message = item?.msg || "Validation error";

        return location
          ? location + ": " + message
          : message;
      })
      .join(" | ");
  }

  if (detail && typeof detail === "object") {
    return (
      detail.message ||
      detail.error ||
      JSON.stringify(detail)
    );
  }

  return fallback;
}

// ======================================================
// MAIN APP
// ======================================================

function App() {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function checkLogin() {
      const token = localStorage.getItem("krikbuzz_token");

      if (!token) {
        setChecking(false);
        return;
      }

      try {
        const result = await getMyProfile();

        if (!cancelled) {
          setUser(result?.user || result);
        }
      } catch {
        localStorage.removeItem("krikbuzz_token");

        if (!cancelled) {
          setUser(null);
        }
      } finally {
        if (!cancelled) {
          setChecking(false);
        }
      }
    }

    checkLogin();

    return () => {
      cancelled = true;
    };
  }, []);

  if (checking) {
    return (
      <div className="loading-screen">
        Loading Krikbuzz Live...
      </div>
    );
  }

  if (!user) {
    return (
      <Auth
        onLogin={(loggedInUser) =>
          setUser(loggedInUser?.user || loggedInUser)
        }
      />
    );
  }

  return (
    <Dashboard
      user={user}
      onLogout={() => {
        logoutUser();
        localStorage.removeItem("krikbuzz_token");
        setUser(null);
      }}
    />
  );
}

// ======================================================
// DASHBOARD
// ======================================================

function Dashboard({ user, onLogout }) {
  const [activePage, setActivePage] = useState("Overview");

  const [matches, setMatches] = useState([]);
  const [selectedMatch, setSelectedMatch] = useState(null);

  const [balls, setBalls] = useState([]);
  const [predictions, setPredictions] = useState([]);
  const [leaderboard, setLeaderboard] = useState([]);
  const [insights, setInsights] = useState([]);

  const [chatMessages, setChatMessages] = useState([]);
  const [chatText, setChatText] = useState("");
  const [chatSending, setChatSending] = useState(false);
  const [chatError, setChatError] = useState("");

  const [askQuestion, setAskQuestion] = useState("");
  const [askAnswer, setAskAnswer] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const token = localStorage.getItem("krikbuzz_token");

  const lastSeqRef = useRef(0);
  const ballSocketRef = useRef(null);
  const chatSocketRef = useRef(null);

  // ----------------------------------------------------
  // COMMON API REQUEST
  // ----------------------------------------------------

  const request = useCallback(
    async (url, options = {}) => {
      const response = await fetch(API + url, {
        ...options,
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + token,
          ...options.headers,
        },
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        const message = getErrorMessage(
          data?.detail,
          data?.message || "Request failed (" + response.status + ")"
        );

        throw new Error(message);
      }

      return data;
    },
    [token]
  );

  // ----------------------------------------------------
  // LOAD MATCHES
  // ----------------------------------------------------

  const loadMatches = useCallback(async () => {
    try {
      const data = await request("/api/matches");

      const list = Array.isArray(data)
        ? data
        : data.matches || [];

      setMatches(list);

      setSelectedMatch((current) => {
        if (!current && list.length) {
          return list[0];
        }

        if (current) {
          const updatedMatch = list.find(
            (match) =>
              String(match.id) === String(current.id)
          );

          return updatedMatch || current;
        }

        return current;
      });

      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [request]);

  useEffect(() => {
    loadMatches();

    const interval = setInterval(loadMatches, 3000);

    return () => clearInterval(interval);
  }, [loadMatches]);

  // ----------------------------------------------------
  // LOAD SELECTED MATCH DATA
  // ----------------------------------------------------

  const loadMatchData = useCallback(
    async (match) => {
      if (!match?.id) return;

      const matchId = match.id;

      const results = await Promise.allSettled([
        request(
          "/api/matches/" +
            encodeURIComponent(matchId) +
            "/balls?since=0"
        ),
        request(
          "/api/matches/" +
            encodeURIComponent(matchId) +
            "/predictions"
        ),
        request(
          "/api/matches/" +
            encodeURIComponent(matchId) +
            "/leaderboard"
        ),
        request(
          "/api/matches/" +
            encodeURIComponent(matchId) +
            "/insights"
        ),
      ]);

      if (
        String(selectedMatch?.id) !== String(matchId)
      ) {
        return;
      }

      if (results[0].status === "fulfilled") {
        const list = results[0].value.balls || [];

        setBalls((previous) => {
          const map = new Map();

          previous.forEach((ball) => {
            map.set(Number(ball.seq), ball);
          });

          list.forEach((ball) => {
            map.set(Number(ball.seq), ball);
          });

          const merged = [...map.values()].sort(
            (a, b) =>
              Number(a.seq || 0) - Number(b.seq || 0)
          );

          lastSeqRef.current = merged.reduce(
            (maximum, ball) =>
              Math.max(maximum, Number(ball.seq || 0)),
            0
          );

          return merged;
        });
      }

      if (results[1].status === "fulfilled") {
        setPredictions(
          results[1].value.predictions || []
        );
      }

      if (results[2].status === "fulfilled") {
        setLeaderboard(
          results[2].value.leaderboard || []
        );
      }

      if (results[3].status === "fulfilled") {
        setInsights(
          results[3].value.insights || []
        );
      }
    },
    [request, selectedMatch?.id]
  );

  useEffect(() => {
    if (!selectedMatch) return;

    setBalls([]);
    setPredictions([]);
    setLeaderboard([]);
    setInsights([]);
    setChatMessages([]);

    setChatText("");
    setChatError("");

    setAskAnswer("");
    setAskError("");
    setAskQuestion("");

    lastSeqRef.current = 0;

    loadMatchData(selectedMatch);
  }, [selectedMatch?.id, loadMatchData]);

  // ----------------------------------------------------
  // LIVE BALL WEBSOCKET
  // ----------------------------------------------------

  useEffect(() => {
    if (!selectedMatch?.id) return;

    let socket = null;
    let reconnectTimer = null;
    let reconnectAttempts = 0;
    let cancelled = false;

    const matchId = selectedMatch.id;

    function connectSocket() {
      if (cancelled) return;

      socket = new WebSocket(
        "ws://127.0.0.1:8001/ws?matchId=" +
          encodeURIComponent(matchId) +
          "&since=" +
          lastSeqRef.current
      );

      ballSocketRef.current = socket;

      socket.onopen = () => {
        reconnectAttempts = 0;
        console.log("Live cricket WebSocket connected.");
      };

      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);

          if (
            message.type === "ball" &&
            message.data
          ) {
            const ball = message.data;

            setBalls((previous) => {
              const exists = previous.some(
                (item) =>
                  Number(item.seq) === Number(ball.seq)
              );

              if (exists) return previous;

              lastSeqRef.current = Math.max(
                lastSeqRef.current,
                Number(ball.seq || 0)
              );

              return [...previous, ball].sort(
                (a, b) =>
                  Number(a.seq || 0) - Number(b.seq || 0)
              );
            });
          }

          if (
            message.type === "commentary_update" &&
            message.data
          ) {
            const updatedBall = message.data;

            setBalls((previous) =>
              previous.map((ball) =>
                Number(ball.seq) ===
                Number(updatedBall.seq)
                  ? { ...ball, ...updatedBall }
                  : ball
              )
            );
          }
        } catch (err) {
          console.error("Live update error:", err);
        }
      };

      socket.onerror = () => {
        console.log("Live cricket WebSocket error.");
      };

      socket.onclose = () => {
        if (cancelled) return;

        reconnectAttempts += 1;

        const delay = Math.min(
          1000 * Math.pow(2, reconnectAttempts - 1),
          15000
        );

        reconnectTimer = setTimeout(
          connectSocket,
          delay
        );
      };
    }

    connectSocket();

    return () => {
      cancelled = true;
      clearTimeout(reconnectTimer);

      if (socket) {
        socket.close();
      }

      if (ballSocketRef.current === socket) {
        ballSocketRef.current = null;
      }
    };
  }, [selectedMatch?.id]);

  // ----------------------------------------------------
  // FAN CHAT WEBSOCKET AND CHAT HISTORY
  // ----------------------------------------------------

  useEffect(() => {
    if (!selectedMatch?.id || !token) return;

    let socket = null;
    let reconnectTimer = null;
    let reconnectAttempts = 0;
    let cancelled = false;

    const matchId = selectedMatch.id;

    async function loadChat() {
      try {
        const data = await request(
          "/api/matches/" +
            encodeURIComponent(matchId) +
            "/chat?limit=50"
        );

        if (!cancelled) {
          setChatMessages((previous) =>
            mergeChatMessages(
              previous,
              data.messages || []
            )
          );
        }
      } catch (err) {
        if (!cancelled) {
          console.error("Chat history error:", err);
          setChatError(err.message);
        }
      }

      if (!cancelled) {
        connectChatSocket();
      }
    }

    function connectChatSocket() {
      if (cancelled) return;

      socket = new WebSocket(
        "ws://127.0.0.1:8001/ws/chat?matchId=" +
          encodeURIComponent(matchId) +
          "&token=" +
          encodeURIComponent(token)
      );

      chatSocketRef.current = socket;

      socket.onopen = () => {
        reconnectAttempts = 0;
        console.log("Fan chat WebSocket connected.");
      };

      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);

          if (
            message.type === "chat" &&
            message.data
          ) {
            setChatMessages((previous) =>
              mergeChatMessages(previous, message.data)
            );
          }
        } catch (err) {
          console.error("Chat update error:", err);
        }
      };

      socket.onerror = () => {
        console.log("Fan chat WebSocket error.");
      };

      socket.onclose = () => {
        if (cancelled) return;

        reconnectAttempts += 1;

        const delay = Math.min(
          1000 * Math.pow(2, reconnectAttempts - 1),
          15000
        );

        reconnectTimer = setTimeout(
          connectChatSocket,
          delay
        );
      };
    }

    loadChat();

    return () => {
      cancelled = true;
      clearTimeout(reconnectTimer);

      if (socket) {
        socket.close();
      }

      if (chatSocketRef.current === socket) {
        chatSocketRef.current = null;
      }
    };
  }, [selectedMatch?.id, token, request]);

  // ----------------------------------------------------
  // SEND FAN CHAT MESSAGE
  // ----------------------------------------------------

  async function sendChat(event) {
    event.preventDefault();

    const messageText = chatText.trim();

    if (
      !messageText ||
      !selectedMatch?.id ||
      chatSending
    ) {
      return;
    }

    const matchId = selectedMatch.id;

    setChatSending(true);
    setChatError("");

    try {
      const result = await request(
        "/api/matches/" +
          encodeURIComponent(matchId) +
          "/chat",
        {
          method: "POST",
          body: JSON.stringify({
            text: messageText,
          }),
        }
      );

      if (result?.chat) {
        setChatMessages((previous) =>
          mergeChatMessages(previous, result.chat)
        );
      } else {
        const history = await request(
          "/api/matches/" +
            encodeURIComponent(matchId) +
            "/chat?limit=50"
        );

        setChatMessages((previous) =>
          mergeChatMessages(
            previous,
            history.messages || []
          )
        );
      }

      setChatText("");
      setChatError("");
    } catch (err) {
      setChatError(
        err.message || "Unable to send your message."
      );
    } finally {
      setChatSending(false);
    }
  }

  // ----------------------------------------------------
  // SUBMIT PREDICTION
  // ----------------------------------------------------

  async function submitPrediction(bucket) {
    if (!selectedMatch?.id) {
      throw new Error("Please select a match first.");
    }

    const userId = user?.id ?? user?.user_id;

    if (userId === undefined || userId === null) {
      throw new Error(
        "Your account ID is missing. Please log out and log in again."
      );
    }

    const username = String(
      user?.name ||
        user?.username ||
        user?.email ||
        "Fan"
    );

    const predictedBucket = String(bucket);

    const payload = {
      user_id: String(userId),
      username: username,
      predicted_bucket: predictedBucket,
    };

    console.log("Prediction payload:", payload);

    const result = await request(
      "/api/matches/" +
        encodeURIComponent(selectedMatch.id) +
        "/predictions",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );

    await loadMatchData(selectedMatch);

    return result;
  }

  // ----------------------------------------------------
  // ASK THE MATCH
  // ----------------------------------------------------

  async function askTheMatch(event) {
    event.preventDefault();

    const question = askQuestion.trim();

    if (!selectedMatch?.id) {
      setAskError("Please select a match first.");
      return;
    }

    if (question.length < 3) {
      setAskError(
        "Please enter a question with at least 3 characters."
      );
      return;
    }

    if (question.length > 500) {
      setAskError(
        "Your question cannot exceed 500 characters."
      );
      return;
    }

    setAsking(true);
    setAskError("");
    setAskAnswer("");

    try {
      const result = await request(
        "/api/matches/" +
          encodeURIComponent(selectedMatch.id) +
          "/ask",
        {
          method: "POST",
          body: JSON.stringify({ question }),
        }
      );

      setAskAnswer(
        result.answer || "No answer was returned."
      );

      setAskQuestion("");
    } catch (err) {
      const message =
        err.message || "Unable to get an AI answer.";

      if (
        message.includes("503") ||
        message.toLowerCase().includes("quota")
      ) {
        setAskError(
          "Ask the Match is temporarily unavailable because the AI service is busy. Please try again later."
        );
      } else {
        setAskError(message);
      }
    } finally {
      setAsking(false);
    }
  }

  const displayName =
    user.name ||
    user.username ||
    user.email?.split("@")[0] ||
    "Fan";

  // ----------------------------------------------------
  // DASHBOARD UI
  // ----------------------------------------------------

  return (
    <div className="dashboard-layout">
      <aside
        className={
          "sidebar " + (sidebarOpen ? "sidebar-open" : "")
        }
      >
        <div className="sidebar-brand">
          <div className="brand-icon">🏏</div>

          <div>
            <h2>
              KRIKBUZZ <span>LIVE</span>
            </h2>

            <small>CRICKET EXPERIENCE</small>
          </div>

          <button
            className="sidebar-close"
            onClick={() => setSidebarOpen(false)}
          >
            ×
          </button>
        </div>

        <div className="sidebar-label">
          MAIN MENU
        </div>

        <nav className="sidebar-nav">
          {NAVIGATION.map((item) => (
            <button
              key={item.name}
              className={
                "sidebar-link " +
                (activePage === item.name ? "active" : "")
              }
              onClick={() => {
                setActivePage(item.name);
                setSidebarOpen(false);
              }}
            >
              <span className="sidebar-icon">
                {item.icon}
              </span>

              <span>{item.name}</span>

              {activePage === item.name && (
                <span className="active-indicator" />
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-live">
            <span className="live-dot" />

            <div>
              <strong>LIVE CENTRE</strong>
              <small>Real-time cricket updates</small>
            </div>
          </div>

          <button
            className="sidebar-link logout-link"
            onClick={onLogout}
          >
            <span className="sidebar-icon">↪</span>
            Logout
          </button>

          <div className="sidebar-version">
            Krikbuzz Live · Version 1.0
          </div>
        </div>
      </aside>

      {sidebarOpen && (
        <div
          className="sidebar-overlay"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <main className="main-area">
        <header className="top-header">
          <div className="header-left">
            <button
              className="menu-toggle"
              onClick={() => setSidebarOpen(true)}
            >
              ☰
            </button>

            <div>
              <div className="breadcrumb">
                KRIKBUZZ LIVE / {activePage.toUpperCase()}
              </div>

              <h1>{activePage}</h1>
            </div>
          </div>

          <div className="header-right">
            <div className="header-live">
              <span className="live-dot" /> LIVE
            </div>

            <div className="header-user">
              <div className="user-avatar">
                {displayName.charAt(0).toUpperCase()}
              </div>

              <div className="user-details">
                <strong>{displayName}</strong>
                <small>Cricket Fan</small>
              </div>
            </div>
          </div>
        </header>

        {error && (
          <div className="error-banner">
            {error}

            <button onClick={() => setError("")}>
              ×
            </button>
          </div>
        )}

        <div className="page-container">
          {loading ? (
            <div className="loading-card">
              Loading dashboard...
            </div>
          ) : (
            <>
              {activePage === "Overview" && (
                <OverviewPage
                  user={user}
                  matches={matches}
                  selectedMatch={selectedMatch}
                  setSelectedMatch={setSelectedMatch}
                  balls={balls}
                  insights={insights}
                  setActivePage={setActivePage}
                />
              )}

              {activePage === "Matches" && (
                <MatchesPage
                  matches={matches}
                  selectedMatch={selectedMatch}
                  setSelectedMatch={setSelectedMatch}
                  balls={balls}
                />
              )}

              {activePage === "Predictions" && (
                <PredictionsPage
                  selectedMatch={selectedMatch}
                  predictions={predictions}
                  submitPrediction={submitPrediction}
                />
              )}

              {activePage === "Leaderboard" && (
                <LeaderboardPage
                  leaderboard={leaderboard}
                />
              )}

              {activePage === "Fan Zone" && (
                <FanZonePage
                  messages={chatMessages}
                  text={chatText}
                  setText={setChatText}
                  sendChat={sendChat}
                  sending={chatSending}
                  error={chatError}
                />
              )}

              {activePage === "AI Cricket Centre" && (
                <AIPage
                  insights={insights}
                  selectedMatch={selectedMatch}
                  question={askQuestion}
                  setQuestion={setAskQuestion}
                  answer={askAnswer}
                  error={askError}
                  asking={asking}
                  askTheMatch={askTheMatch}
                />
              )}

              {activePage === "Analytics" && (
                <AnalyticsPage
                  selectedMatch={selectedMatch}
                  balls={balls}
                />
              )}

              {activePage === "My Profile" && (
                <ProfilePage user={user} />
              )}
            </>
          )}
        </div>

        <footer className="dashboard-footer">
          <span>© 2026 Krikbuzz Live</span>
          <span>Every Ball. Every Moment.</span>
        </footer>
      </main>
    </div>
  );
}

// ======================================================
// OVERVIEW PAGE
// ======================================================

function OverviewPage({
  user,
  matches,
  selectedMatch,
  setSelectedMatch,
  balls,
  insights,
  setActivePage,
}) {
  const liveMatches = matches.filter(
    (match) =>
      String(match.status).toUpperCase() === "LIVE"
  );

  return (
    <>
      <section className="welcome-banner">
        <div>
          <div className="eyebrow">
            <span className="live-dot" />
            YOUR CRICKET HUB
          </div>

          <h2>
            Every Ball. <span>Every Moment.</span>
          </h2>

          <p>
            Welcome back,{" "}
            {user.name || user.username || "Cricket Fan"}.
            Stay connected with live cricket action.
          </p>

          <button
            className="primary-button"
            onClick={() => setActivePage("Matches")}
          >
            Explore Matches <span>→</span>
          </button>
        </div>

        <div className="welcome-art">🏏</div>
      </section>

      <SectionHeading
        title="Match Overview"
        subtitle="Your live cricket centre"
      />

      <div className="overview-grid">
        <StatCard
          label="LIVE MATCHES"
          value={liveMatches.length}
          icon="🏏"
        />

        <StatCard
          label="CURRENT RUNS"
          value={getMatchRuns(selectedMatch)}
          icon="⚡"
        />

        <StatCard
          label="WICKETS"
          value={getMatchWickets(selectedMatch)}
          icon="🎯"
        />

        <StatCard
          label="OVERS"
          value={getMatchOvers(selectedMatch)}
          icon="◷"
        />
      </div>

      <div className="content-grid">
        <section className="panel featured-panel">
          <PanelHeading
            title="Featured Match"
            tag="LIVE"
          />

          {selectedMatch ? (
            <MatchScoreboard
              match={selectedMatch}
              balls={balls}
            />
          ) : (
            <EmptyState text="No matches available right now." />
          )}

          <button
            className="text-button"
            onClick={() => setActivePage("Matches")}
          >
            View all matches →
          </button>
        </section>

        <section className="panel">
          <PanelHeading
            title="Match Insights"
            tag="AI CENTRE"
          />

          {insights.length ? (
            insights.slice(0, 4).map((item, index) => (
              <div className="insight-row" key={index}>
                <span className="insight-mark">✦</span>

                <div>
                  <strong>
                    {item.category || "Match Insight"}
                  </strong>

                  <p>{item.message || item.status}</p>
                </div>
              </div>
            ))
          ) : (
            <EmptyState text="Match insights will appear here." />
          )}
        </section>
      </div>

      <SectionHeading
        title="Available Matches"
        subtitle="Select a match to follow"
      />

      <div className="match-list">
        {matches.map((match) => (
          <MatchCard
            key={match.id}
            match={match}
            selected={
              String(selectedMatch?.id) === String(match.id)
            }
            onClick={() => setSelectedMatch(match)}
          />
        ))}
      </div>
    </>
  );
}

// ======================================================
// MATCHES PAGE
// ======================================================

function MatchesPage({
  matches,
  selectedMatch,
  setSelectedMatch,
  balls,
}) {
  return (
    <>
      <SectionHeading
        title="All Matches"
        subtitle="Follow the action ball by ball"
      />

      <div className="match-list">
        {matches.map((match) => (
          <MatchCard
            key={match.id}
            match={match}
            selected={
              String(selectedMatch?.id) === String(match.id)
            }
            onClick={() => setSelectedMatch(match)}
          />
        ))}
      </div>

      {selectedMatch && (
        <section className="panel match-detail-panel">
          <PanelHeading
            title="Live Scoreboard"
            tag="SELECTED MATCH"
          />

          <MatchScoreboard
            match={selectedMatch}
            balls={balls}
          />

          <BallList balls={balls} />
        </section>
      )}
    </>
  );
}

// ======================================================
// PREDICTIONS PAGE
// ======================================================

function PredictionsPage({
  selectedMatch,
  predictions,
  submitPrediction,
}) {
  const [selectedBucket, setSelectedBucket] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState("");
  const [messageType, setMessageType] = useState("");

  useEffect(() => {
    setSelectedBucket("");
    setMessage("");
    setMessageType("");
  }, [selectedMatch?.id]);

  async function handleSubmit(event) {
    event.preventDefault();

    if (!selectedMatch) {
      setMessage("Please select a match first.");
      setMessageType("error");
      return;
    }

    if (!selectedBucket) {
      setMessage("Please select a prediction.");
      setMessageType("error");
      return;
    }

    setSubmitting(true);
    setMessage("");
    setMessageType("");

    try {
      await submitPrediction(selectedBucket);

      setMessage("Your prediction has been submitted successfully!");
      setMessageType("success");

      setSelectedBucket("");
    } catch (err) {
      setMessage(
        err.message || "Unable to submit your prediction."
      );

      setMessageType("error");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <SectionHeading
        title="Match Predictions"
        subtitle="Predict the runs scored in the next over"
      />

      <section className="panel">
        <PanelHeading
          title={
            selectedMatch
              ? selectedMatch.team1 + " vs " + selectedMatch.team2
              : "Select a match"
          }
          tag="PREDICTIONS"
        />

        <p className="muted-text">
          Choose your prediction for the next over.
        </p>

        <form onSubmit={handleSubmit}>
          <div className="prediction-options">
            {["0-5", "6-10", "11+"].map((bucket) => (
              <button
                key={bucket}
                type="button"
                className={
                  "prediction-option " +
                  (selectedBucket === bucket ? "selected" : "")
                }
                onClick={() => {
                  setSelectedBucket(bucket);
                  setMessage("");
                  setMessageType("");
                }}
                disabled={!selectedMatch || submitting}
                aria-pressed={selectedBucket === bucket}
              >
                <span>{bucket}</span>
                <small>Runs</small>
              </button>
            ))}
          </div>

          <button
            type="submit"
            className="primary-button submit-prediction-btn"
            disabled={!selectedMatch || !selectedBucket || submitting}
          >
            {submitting
              ? "Submitting..."
              : "Submit Prediction →"}
          </button>
        </form>

        {message && (
          <div
            className={
              messageType === "success"
                ? "success-banner"
                : "error-banner"
            }
            role="status"
          >
            {message}
          </div>
        )}
      </section>

      <section className="panel">
        <PanelHeading title="Prediction History" />

        {predictions.length ? (
          predictions.map((item, index) => (
            <div
              className="history-row"
              key={item.id || index}
            >
              <span>Over {item.over ?? "—"}</span>

              <strong>
                {item.predicted_bucket || item.bucket || "—"} runs
              </strong>

              <span>{item.points ?? 0} points</span>
            </div>
          ))
        ) : (
          <EmptyState text="Your predictions will appear here." />
        )}
      </section>
    </>
  );
}

// ======================================================
// LEADERBOARD PAGE
// ======================================================

function LeaderboardPage({ leaderboard }) {
  return (
    <>
      <SectionHeading
        title="Leaderboard"
        subtitle="See who's leading the game"
      />

      <section className="panel">
        <PanelHeading
          title="Top Cricket Fans"
          tag="RANKINGS"
        />

        {leaderboard.length ? (
          leaderboard.map((item, index) => (
            <div
              className="leader-row"
              key={item.user_id || index}
            >
              <div className="leader-rank">
                {index + 1}
              </div>

              <div className="leader-avatar">
                {(item.username || item.name || "F")
                  .charAt(0)
                  .toUpperCase()}
              </div>

              <strong>
                {item.username || item.name || "Fan"}
              </strong>

              <span className="leader-points">
                {item.points ?? 0} pts
              </span>
            </div>
          ))
        ) : (
          <EmptyState text="Leaderboard data is not available yet." />
        )}
      </section>
    </>
  );
}

// ======================================================
// FAN ZONE PAGE
// ======================================================

function FanZonePage({
  messages,
  text,
  setText,
  sendChat,
  sending,
  error,
}) {
  return (
    <>
      <SectionHeading
        title="Fan Zone"
        subtitle="Share your match excitement with other fans"
      />

      <section className="panel chat-panel">
        <PanelHeading
          title="Live Fan Chat"
          tag="COMMUNITY"
        />

        <div
          className="chat-messages"
          aria-live="polite"
          aria-label="Fan chat messages"
        >
          {messages.length ? (
            messages.map((message, index) => (
              <div
                className="chat-message"
                key={message.id || index}
              >
                <div className="chat-avatar">
                  {(message.username || "F")
                    .charAt(0)
                    .toUpperCase()}
                </div>

                <div className="chat-message-content">
                  <strong>
                    {message.username || "Fan"}
                  </strong>

                  <p>{message.text}</p>
                </div>
              </div>
            ))
          ) : (
            <EmptyState text="No messages yet. Start the conversation!" />
          )}
        </div>

        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form className="chat-form" onSubmit={sendChat}>
          <input
            type="text"
            value={text}
            onChange={(event) =>
              setText(event.target.value)
            }
            placeholder="Share your thoughts..."
            maxLength={500}
            disabled={sending}
            aria-label="Your chat message"
          />

          <button
            className="primary-button"
            type="submit"
            disabled={sending || !text.trim()}
          >
            {sending ? "Sending..." : "Send ↗"}
          </button>
        </form>
      </section>
    </>
  );
}

// ======================================================
// AI CRICKET CENTRE
// ======================================================

function AIPage({
  insights,
  selectedMatch,
  question,
  setQuestion,
  answer,
  error,
  asking,
  askTheMatch,
}) {
  return (
    <>
      <SectionHeading
        title="AI Cricket Centre"
        subtitle="Intelligent insights and AI-powered match assistance"
      />

      <section className="panel">
        <PanelHeading
          title="Ask the Match"
          tag="AI ASSISTANT"
        />

        <p className="muted-text">
          Ask questions about the selected match. The AI assistant
          uses available match information to answer.
        </p>

        <div className="ask-match-info">
          <strong>Selected Match:</strong>{" "}
          {selectedMatch
            ? selectedMatch.team1 + " vs " + selectedMatch.team2
            : "No match selected"}
        </div>

        <form
          className="chat-form"
          onSubmit={askTheMatch}
        >
          <input
            type="text"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Example: What is the current score?"
            maxLength={500}
            minLength={3}
            disabled={!selectedMatch || asking}
          />

          <button
            className="primary-button"
            type="submit"
            disabled={!selectedMatch || asking}
          >
            {asking ? "Thinking..." : "Ask AI ↗"}
          </button>
        </form>

        {asking && (
          <div className="empty-state">
            AI is analysing the match. Please wait...
          </div>
        )}

        {error && (
          <div className="error-banner">
            {error}
          </div>
        )}

        {answer && (
          <div className="ai-insight-card">
            <span>✦</span>

            <div>
              <strong>AI Match Answer</strong>
              <p>{answer}</p>
            </div>
          </div>
        )}
      </section>

      <section className="panel">
        <PanelHeading
          title="Match Intelligence"
          tag="AI INSIGHTS"
        />

        <h3>
          {selectedMatch
            ? selectedMatch.team1 + " vs " + selectedMatch.team2
            : "Live Match"}
        </h3>

        {insights.length ? (
          insights.map((item, index) => (
            <div
              className="ai-insight-card"
              key={index}
            >
              <span>✦</span>

              <div>
                <strong>
                  {item.category || "Cricket Insight"}
                </strong>

                <p>
                  {item.message || "Insight unavailable."}
                </p>

                <small>
                  {item.status || "ANALYSIS"}
                </small>
              </div>
            </div>
          ))
        ) : (
          <EmptyState text="AI insights will appear here when available." />
        )}
      </section>
    </>
  );
}

// ======================================================
// ANALYTICS PAGE
// ======================================================

function AnalyticsPage({ selectedMatch, balls }) {
  const totalRuns = balls.reduce(
    (total, ball) =>
      total +
      Number(ball.runs ?? ball.total_runs ?? 0),
    0
  );

  const wickets = balls.filter(
    (ball) =>
      ball.wicket === true ||
      (typeof ball.wicket === "number" && ball.wicket > 0)
  ).length;

  return (
    <>
      <SectionHeading
        title="Match Analytics"
        subtitle="Match performance statistics"
      />

      <div className="overview-grid">
        <StatCard
          label="BALLS RECORDED"
          value={balls.length}
          icon="🏏"
        />

        <StatCard
          label="RUNS IN FEED"
          value={totalRuns}
          icon="⚡"
        />

        <StatCard
          label="WICKETS IN FEED"
          value={wickets}
          icon="🎯"
        />

        <StatCard
          label="MATCH ID"
          value={selectedMatch?.id ?? "—"}
          icon="▤"
        />
      </div>

      <section className="panel">
        <PanelHeading title="Recent Deliveries" />
        <BallList balls={balls} />
      </section>
    </>
  );
}

// ======================================================
// PROFILE PAGE
// ======================================================

function ProfilePage({ user }) {
  return (
    <>
      <SectionHeading
        title="My Profile"
        subtitle="Your Krikbuzz Live account"
      />

      <section className="panel profile-panel">
        <div className="profile-avatar">
          {(
            user.name ||
            user.username ||
            user.email ||
            "F"
          )
            .charAt(0)
            .toUpperCase()}
        </div>

        <h2>
          {user.name || user.username || "Cricket Fan"}
        </h2>

        <p>{user.email || "Email not available"}</p>

        <div className="profile-info">
          <div>
            <span>Account ID</span>
            <strong>{user.id ?? user.user_id ?? "—"}</strong>
          </div>

          <div>
            <span>Role</span>
            <strong>{user.role || "Fan"}</strong>
          </div>
        </div>
      </section>
    </>
  );
}

// ======================================================
// MATCH SCOREBOARD
// ======================================================

function MatchScoreboard({ match, balls }) {
  const team1 =
    match.team1 ||
    match.team_a ||
    match.team1_name ||
    "Team 1";

  const team2 =
    match.team2 ||
    match.team_b ||
    match.team2_name ||
    "Team 2";

  return (
    <div className="scoreboard">
      <div className="scoreboard-teams">
        <div className="team-block">
          <div className="team-badge">🏏</div>
          <strong>{team1}</strong>
        </div>

        <div className="score-divider">VS</div>

        <div className="team-block">
          <div className="team-badge">🏏</div>
          <strong>{team2}</strong>
        </div>
      </div>

      <div className="score-main">
        <strong>{getMatchScore(match)}</strong>
        <span>{getMatchOvers(match)} overs</span>
      </div>

      <div className="score-status">
        <span className="live-dot" />
        {match.status || "Match in progress"}
      </div>

      <div className="score-balls">
        {balls.slice(-6).map((ball, index) => (
          <span key={ball.seq || index}>
            {ball.wicket
              ? "W"
              : ball.runs ?? ball.total_runs ?? 0}
          </span>
        ))}
      </div>
    </div>
  );
}

// ======================================================
// MATCH CARD
// ======================================================

function MatchCard({ match, selected, onClick }) {
  const team1 =
    match.team1 ||
    match.team_a ||
    match.team1_name ||
    "Team 1";

  const team2 =
    match.team2 ||
    match.team_b ||
    match.team2_name ||
    "Team 2";

  return (
    <button
      className={
        "match-card " +
        (selected ? "match-selected" : "")
      }
      onClick={onClick}
    >
      <div className="match-card-top">
        <span className="match-status">
          <span className="live-dot" />
          {match.status || "LIVE"}
        </span>

        <span className="match-id">
          MATCH #{match.id}
        </span>
      </div>

      <div className="match-card-teams">
        <strong>{team1}</strong>
        <span>VS</span>
        <strong>{team2}</strong>
      </div>

      <div className="match-card-bottom">
        <strong>{getMatchScore(match)}</strong>
        <span>{getMatchOvers(match)} overs</span>
      </div>
    </button>
  );
}

// ======================================================
// BALL-BY-BALL LIST
// ======================================================

function BallList({ balls }) {
  if (!balls.length) {
    return (
      <EmptyState text="Ball-by-ball commentary will appear here." />
    );
  }

  return (
    <div className="ball-list">
      {balls.slice(-20).reverse().map((ball, index) => (
        <div
          className="ball-row"
          key={ball.seq || index}
        >
          <span className="ball-over">
            {ball.over_number ?? ball.over ?? "—"}.
            {ball.ball_number ?? ball.ball ?? "—"}
          </span>

          <span className="ball-result">
            {ball.wicket
              ? "WICKET"
              : String(ball.runs ?? ball.total_runs ?? 0) + " RUNS"}
          </span>

          <span className="ball-commentary">
            {ball.commentary ||
              ball.description ||
              "Delivery recorded"}
          </span>
        </div>
      ))}
    </div>
  );
}

// ======================================================
// COMMON COMPONENTS
// ======================================================

function StatCard({ label, value, icon }) {
  return (
    <div className="stat-card">
      <div className="stat-card-top">
        <span>{label}</span>
        <div className="stat-icon">{icon}</div>
      </div>

      <strong>{value}</strong>

      <small>LIVE MATCH DATA</small>
    </div>
  );
}

function SectionHeading({ title, subtitle }) {
  return (
    <div className="section-heading">
      <div>
        <h2>{title}</h2>
        <p>{subtitle}</p>
      </div>
    </div>
  );
}

function PanelHeading({ title, tag }) {
  return (
    <div className="panel-heading">
      <h3>{title}</h3>
      {tag && <span>{tag}</span>}
    </div>
  );
}

function EmptyState({ text }) {
  return (
    <div className="empty-state">
      {text}
    </div>
  );
}

export default App;