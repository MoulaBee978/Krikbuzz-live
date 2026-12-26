import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

const MATCH_ID = 'demo';
const TOKEN_KEY = 'krikbuzz.accessToken';
const API = import.meta.env.VITE_API_BASE_URL || '/api';
const WS_BASE = import.meta.env.VITE_WS_URL || '';

async function request(path, { token, ...options } = {}) {
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers: {
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
  return body;
}

function formatOvers(legalBalls = 0) {
  return `${Math.floor(legalBalls / 6)}.${legalBalls % 6}`;
}

function AuthDialog({ onClose, onAuth }) {
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      const body = { email, password, ...(mode === 'signup' ? { name } : {}) };
      const result = await request(`/auth/${mode === 'signup' ? 'signup' : 'login'}`, {
        method: 'POST', body: JSON.stringify(body),
      });
      onAuth(result);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="auth-dialog" role="dialog" aria-modal="true" aria-labelledby="auth-title">
        <button className="icon-button dialog-close" onClick={onClose} aria-label="Close sign in dialog">×</button>
        <span className="brand-mark small">K</span>
        <p className="eyebrow">YOUR SEAT IN THE STANDS</p>
        <h2 id="auth-title">{mode === 'login' ? 'Welcome back' : 'Join the match'}</h2>
        <p className="muted">Sign in to predict, chat and climb the fan leaderboard.</p>
        <form onSubmit={submit} className="auth-form">
          {mode === 'signup' && <label>Your name<input autoComplete="name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></label>}
          <label>Email address<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label>Password<input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'signup' ? 10 : 1} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          {error && <p className="inline-error" role="alert">{error}</p>}
          <button className="button primary full" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</button>
        </form>
        <p className="auth-switch">{mode === 'login' ? 'New to Krikbuzz?' : 'Already have an account?'} <button onClick={() => { setError(''); setMode(mode === 'login' ? 'signup' : 'login'); }}>{mode === 'login' ? 'Create account' : 'Sign in'}</button></p>
      </section>
    </div>
  );
}

function BallChip({ ball }) {
  const label = ball.wicket ? 'W' : ball.extra_type === 'wide' ? 'Wd' : ball.extra_type === 'no_ball' ? 'Nb' : ball.runs;
  const tone = ball.wicket ? 'wicket' : ball.runs === 4 || ball.runs === 6 ? 'boundary' : ball.runs === 0 ? 'dot' : '';
  return <span className={`ball-chip ${tone}`} title={ball.commentary || `${ball.runs} runs`}>{label}</span>;
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) || '');
  const [user, setUser] = useState(null);
  const [showAuth, setShowAuth] = useState(false);
  const [match, setMatch] = useState(null);
  const [initialLoading, setInitialLoading] = useState(true);
  const [isOffline, setIsOffline] = useState(!navigator.onLine);
  const [balls, setBalls] = useState([]);
  const [chat, setChat] = useState([]);
  const [leaders, setLeaders] = useState([]);
  const [connection, setConnection] = useState('connecting');
  const [pageError, setPageError] = useState('');
  const [activeTab, setActiveTab] = useState('live');
  const [bucket, setBucket] = useState('0-5');
  const [predictionStatus, setPredictionStatus] = useState('');
  const [chatText, setChatText] = useState('');
  const [chatStatus, setChatStatus] = useState('');
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [asking, setAsking] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const chatEndRef = useRef(null);
  const seqRef = useRef(0);
  const currentInnings = useMemo(() => match?.innings?.find((innings) => innings.innings === match.current_innings), [match]);
  const currentOverStarted = useMemo(() => balls.some((ball) => ball.innings === match?.current_innings && ball.over === Math.floor((currentInnings?.legal_balls || 0) / 6) + 1), [balls, currentInnings, match]);
  const canPredict = Boolean(user && currentInnings && !currentOverStarted && match?.status === 'live');

  const refreshMatch = useCallback(async () => {
    const [matches, leaderboard, chatResult] = await Promise.all([
      request('/matches'), request(`/matches/${MATCH_ID}/leaderboard`), request(`/matches/${MATCH_ID}/chat`),
    ]);
    setMatch(matches.find((item) => item.id === MATCH_ID) || null);
    setLeaders(leaderboard.leaderboard || []);
    setChat(chatResult.messages || []);
  }, []);

  useEffect(() => {
    let cancelled = false;
    request('/matches').then((items) => {
      if (!cancelled) setMatch(items.find((item) => item.id === MATCH_ID) || null);
    }).catch((err) => setPageError(err.message)).finally(() => {
      if (!cancelled) setInitialLoading(false);
    });
    request(`/matches/${MATCH_ID}/balls?since=0`).then(({ balls: initial }) => {
      if (cancelled) return;
      setBalls((current) => {
        const map = new Map(current.map((ball) => [ball.seq, ball]));
        initial.forEach((ball) => map.set(ball.seq, ball));
        const next = [...map.values()].sort((a, b) => a.seq - b.seq);
        seqRef.current = Math.max(seqRef.current, ...next.map((ball) => ball.seq), 0);
        return next;
      });
    }).catch((err) => { if (!cancelled) setPageError(err.message); });
    request(`/matches/${MATCH_ID}/leaderboard`).then((data) => !cancelled && setLeaders(data.leaderboard || [])).catch(() => {});
    request(`/matches/${MATCH_ID}/chat`).then((data) => !cancelled && setChat(data.messages || [])).catch(() => {});
    const poll = window.setInterval(() => { refreshMatch().catch(() => {}); }, 10000);
    return () => { cancelled = true; window.clearInterval(poll); };
  }, [refreshMatch]);

  useEffect(() => {
    if (!token) { setUser(null); return; }
    request('/auth/me', { token }).then(setUser).catch(() => {
      setToken(''); setUser(null); localStorage.removeItem(TOKEN_KEY);
    });
  }, [token]);

  useEffect(() => {
    let active = true;
    let socket;
    let timer;
    let reconnectDelay = 500;
    const connect = () => {
      if (!active) return;
      const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const socketOrigin = WS_BASE || `${scheme}//${window.location.host}`;
      socket = new WebSocket(`${socketOrigin}/ws?matchId=${MATCH_ID}&since=${seqRef.current}`);
      socket.onopen = () => { reconnectDelay = 500; setConnection('live'); };
      socket.onmessage = (event) => {
        let message;
        try { message = JSON.parse(event.data); } catch { return; }
        if (message.type === 'ball') {
          setBalls((current) => {
            if (current.some((ball) => ball.seq === message.seq)) return current;
            const next = [...current, message].sort((a, b) => a.seq - b.seq);
            seqRef.current = Math.max(seqRef.current, message.seq);
            return next;
          });
          refreshMatch().catch(() => {});
        } else if (message.type === 'commentary') {
          setBalls((current) => current.map((ball) => ball.seq === message.seq ? { ...ball, commentary: message.commentary, commentary_status: 'ready' } : ball));
        } else if (message.type === 'chat') {
          setChat((current) => current.some((item) => item.id === message.id) ? current : [...current.slice(-49), message]);
        }
      };
      socket.onclose = () => {
        if (!active) return;
        setConnection('reconnecting');
        timer = window.setTimeout(connect, reconnectDelay);
        reconnectDelay = Math.min(reconnectDelay * 1.8, 8000);
      };
      socket.onerror = () => socket.close();
    };
    connect();
    return () => { active = false; window.clearTimeout(timer); socket?.close(); };
  }, [refreshMatch]);

  useEffect(() => { chatEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [chat]);

  useEffect(() => {
    const updateOnlineState = () => setIsOffline(!navigator.onLine);
    window.addEventListener('online', updateOnlineState);
    window.addEventListener('offline', updateOnlineState);
    return () => {
      window.removeEventListener('online', updateOnlineState);
      window.removeEventListener('offline', updateOnlineState);
    };
  }, []);

  function onAuth(result) {
    localStorage.setItem(TOKEN_KEY, result.token);
    setToken(result.token);
    setUser(result.user);
  }

  function signOut() {
    localStorage.removeItem(TOKEN_KEY);
    setToken(''); setUser(null);
  }

  async function submitPrediction(event) {
    event.preventDefault();
    setPredictionStatus('');
    try {
      await request(`/matches/${MATCH_ID}/predictions`, { token, method: 'POST', body: JSON.stringify({ innings: currentInnings.innings, over: Math.floor(currentInnings.legal_balls / 6) + 1, bucket }) });
      setPredictionStatus('Prediction locked in. Good luck!');
      const data = await request(`/matches/${MATCH_ID}/leaderboard`);
      setLeaders(data.leaderboard || []);
    } catch (err) { setPredictionStatus(err.message); }
  }

  async function submitChat(event) {
    event.preventDefault();
    setChatStatus('');
    try {
      const message = await request(`/matches/${MATCH_ID}/chat`, { token, method: 'POST', body: JSON.stringify({ text: chatText }) });
      setChat((current) => current.some((item) => item.id === message.id) ? current : [...current.slice(-49), message]);
      setChatText('');
    } catch (err) { setChatStatus(err.message); }
  }

  async function askMatch(event) {
    event.preventDefault();
    setAsking(true); setAnswer('');
    try {
      const data = await request(`/matches/${MATCH_ID}/ask`, { method: 'POST', body: JSON.stringify({ question }) });
      setAnswer(data.answer);
    } catch (err) { setAnswer(err.message); }
    finally { setAsking(false); }
  }

  async function simulate() {
    setSimulating(true);
    try { await request(`/matches/${MATCH_ID}/simulate`, { token, method: 'POST' }); }
    catch (err) { setPageError(err.message); }
    finally { setSimulating(false); }
  }

  const recentBalls = balls.slice(-12).reverse();
  const currentScore = currentInnings || { runs: 0, wickets: 0, legal_balls: 0, run_rate: 0 };

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#home" aria-label="Krikbuzz Live home"><span className="brand-mark">K</span><span>KRIKBUZZ<span className="brand-light"> LIVE</span></span></a>
        <div className="topbar-right"><span className={`connection ${connection}`}><i />{connection === 'live' ? 'LIVE UPDATES' : connection === 'reconnecting' ? 'RECONNECTING' : 'CONNECTING'}</span>
          {user ? <div className="user-menu"><span className="avatar" aria-hidden="true">{user.name.slice(0, 1).toUpperCase()}</span><span className="user-name">{user.name}</span><button className="text-button" onClick={signOut}>Sign out</button></div> : <button className="button ghost" onClick={() => setShowAuth(true)}>Sign in <span aria-hidden="true">↗</span></button>}
        </div>
      </header>

      <main className="page-wrap" id="home">
        <div className="page-heading"><div><p className="eyebrow"><span className="live-dot" /> INTERNATIONAL T20 · MATCH CENTRE</p><h1>The game, <em>as it happens.</em></h1></div><div className="match-meta"><span className="meta-icon">◷</span><span>DEMO MATCH <b>·</b> ALWAYS LIVE</span></div></div>
        {isOffline && <div className="offline-banner" role="status">You are offline. Showing the most recently available scorecard.</div>}
        {pageError && <div className="alert" role="alert">{pageError}<button onClick={() => { setPageError(''); setInitialLoading(true); refreshMatch().catch((err) => setPageError(err.message)).finally(() => setInitialLoading(false)); }} aria-label="Retry loading match">Retry</button><button onClick={() => setPageError('')} aria-label="Dismiss error">×</button></div>}
        {initialLoading && <div className="loading-state" role="status" aria-live="polite">Loading live match score…</div>}

        <section className="score-hero" aria-label="Live match score">
          <div className="score-topline"><span><i className="live-dot" /> LIVE MATCH</span><span>{match?.status === 'completed' ? 'FULL TIME' : `${match?.current_innings || 1}${(match?.current_innings || 1) % 2 ? 'ST' : 'ND'} INNINGS`}</span></div>
          <div className="score-main">
            <div className="team-side"><div className="team-flag india">IND</div><div><h2>{match?.home_team || 'India'}</h2><p>THE MEN IN BLUE</p></div></div>
            <div className="score-center"><div className="scoreline" aria-label={`${currentScore.runs} runs for ${currentScore.wickets} wickets`}>{currentScore.runs}<span>/</span>{currentScore.wickets}</div><div className="overs">{formatOvers(currentScore.legal_balls)} <span>OVERS</span></div></div>
            <div className="team-side away"><div><h2>{match?.away_team || 'Australia'}</h2><p>THE BAGGY GREENS</p></div><div className="team-flag aus">AUS</div></div>
          </div>
          <div className="score-footer"><div><span className="stat-label">CURRENT RUN RATE</span><strong>{Number(currentScore.run_rate || 0).toFixed(2)}</strong></div><div><span className="stat-label">INNINGS</span><strong>{match?.current_innings || 1}<small> / 2</small></strong></div><div className="recent-strip"><span className="stat-label">RECENT BALLS</span><div className="ball-row">{recentBalls.length ? recentBalls.map((ball) => <BallChip key={ball.seq} ball={ball} />) : <span className="muted small-text">Waiting for first ball</span>}</div></div></div>
        </section>

        <nav className="tab-bar" aria-label="Match centre sections" role="tablist">
          {[['live', '◉', 'Live feed'], ['predict', '◈', 'Predict'], ['fans', '♧', 'Fans & chat'], ['ask', '✳', 'Ask the match']].map(([key, icon, label]) => <button key={key} role="tab" aria-selected={activeTab === key} className={`tab ${activeTab === key ? 'selected' : ''}`} onClick={() => setActiveTab(key)}><span aria-hidden="true">{icon}</span>{label}{key === 'fans' && chat.length > 0 && <b className="tab-count">{chat.length}</b>}</button>)}
        </nav>

        {activeTab === 'live' && <div className="content-grid">
          <section className="panel commentary-panel"><div className="panel-heading"><div><p className="eyebrow">BALL BY BALL</p><h2>Commentary</h2></div><span className="live-pill"><i /> LIVE</span></div>
            <div className="commentary-list" aria-live="polite">{balls.length === 0 ? <div className="empty-state"><span>🏏</span><h3>Getting the pitch ready</h3><p>The demo match will start delivering balls shortly.</p></div> : [...balls].reverse().map((ball) => <article className="delivery" key={ball.seq}><div className="delivery-over">{ball.over}.{ball.ball}<span>{ball.innings === 1 ? '1ST' : '2ND'}</span></div><div className="delivery-body"><div className="delivery-title"><span className={`delivery-result ${ball.wicket ? 'is-wicket' : ''}`}>{ball.wicket ? 'WICKET' : ball.extra_type ? ball.extra_type.replace('_', ' ').toUpperCase() : ball.runs === 0 ? 'DOT BALL' : `${ball.runs} RUN${ball.runs === 1 ? '' : 'S'}`}</span><span className="delivery-batter">{ball.batter || 'At the crease'}</span></div><p>{ball.commentary || (ball.wicket ? 'A wicket falls.' : `${ball.runs} run${ball.runs === 1 ? '' : 's'} from the delivery.`)}</p></div><BallChip ball={ball} /></article>)}</div>
          </section>
          <aside className="side-column"><section className="panel prediction-card"><div className="panel-heading"><div><p className="eyebrow">FAN PREDICTIONS</p><h2>Call the over</h2></div><span className="sparkle">✦</span></div><p className="panel-copy">How many runs will come in over {Math.floor((currentScore.legal_balls || 0) / 6) + 1}?</p>
            <form onSubmit={submitPrediction}><div className="bucket-options">{['0-5', '6-10', '11+'].map((option) => <label key={option} className={`bucket-option ${bucket === option ? 'chosen' : ''}`}><input type="radio" name="bucket" value={option} checked={bucket === option} onChange={() => setBucket(option)} disabled={!canPredict} /><span>{option}</span><small>RUNS</small></label>)}</div>{user ? <button className="button primary full" disabled={!canPredict}>{canPredict ? 'Lock my prediction' : 'Prediction locked'}</button> : <button type="button" className="button primary full" onClick={() => setShowAuth(true)}>Sign in to predict</button>}</form>{!user && <button className="subtle-link" onClick={() => setShowAuth(true)}>Create a free fan account →</button>}{predictionStatus && <p className="feedback" role="status">{predictionStatus}</p>}</section>
            <Leaderboard leaders={leaders} />
            {user?.role === 'admin' && <section className="panel admin-card"><div><p className="eyebrow">MATCH OPERATIONS</p><h3>Admin controls</h3></div><button className="button secondary" onClick={simulate} disabled={simulating}>{simulating ? 'Delivering…' : 'Simulate a ball'}</button></section>}
          </aside>
        </div>}

        {activeTab === 'predict' && <div className="content-grid"><section className="panel prediction-feature"><p className="eyebrow">MAKE YOUR CALL</p><h2>Every over is a new chance.</h2><p className="panel-copy">Predict the total runs in the next over. Exact bucket earns 10 points; one bucket away earns 3. Predictions close as soon as the over begins.</p><div className="prediction-over">INNINGS {currentInnings?.innings || 1}<b>OVER {Math.floor((currentScore.legal_balls || 0) / 6) + 1}</b></div><form onSubmit={submitPrediction}><div className="bucket-options large">{['0-5', '6-10', '11+'].map((option) => <label key={option} className={`bucket-option ${bucket === option ? 'chosen' : ''}`}><input type="radio" name="bucket2" value={option} checked={bucket === option} onChange={() => setBucket(option)} disabled={!canPredict} /><span>{option}</span><small>RUNS</small></label>)}</div>{user ? <button className="button primary" disabled={!canPredict}>{canPredict ? 'Lock prediction' : 'Over prediction closed'}</button> : <button type="button" className="button primary" onClick={() => setShowAuth(true)}>Sign in to play</button>}</form>{predictionStatus && <p className="feedback" role="status">{predictionStatus}</p>}</section><aside><Leaderboard leaders={leaders} /></aside></div>}

        {activeTab === 'fans' && <div className="content-grid"><section className="panel chat-panel"><div className="panel-heading"><div><p className="eyebrow">THE STANDS</p><h2>Fan chat</h2></div><span className="online-label"><i /> LIVE ROOM</span></div><p className="panel-copy">Keep it friendly. Five messages per 10 seconds per fan.</p><div className="chat-messages" aria-live="polite">{chat.length ? chat.map((message) => <div className="chat-message" key={message.id}><span className="avatar chat-avatar">{(message.user || '?').slice(0, 1).toUpperCase()}</span><div><strong>{message.user || 'Fan'}</strong><p>{message.text}</p></div></div>) : <div className="empty-state compact"><span>💬</span><h3>Be the first in the stands</h3><p>Start the match conversation.</p></div>}<div ref={chatEndRef} /></div><form className="chat-form" onSubmit={submitChat}><label className="sr-only" htmlFor="chat-message">Write a chat message</label><input id="chat-message" value={chatText} onChange={(e) => setChatText(e.target.value)} placeholder={user ? 'Say something about the match…' : 'Sign in to join the chat'} maxLength={500} disabled={!user} /><button className="button primary" disabled={!user || !chatText.trim()}>Send <span aria-hidden="true">↑</span></button></form>{!user && <button className="subtle-link" onClick={() => setShowAuth(true)}>Sign in to join the chat →</button>}{chatStatus && <p className="feedback error-text" role="alert">{chatStatus}</p>}</section><aside className="panel community-card"><span className="community-icon">♧</span><p className="eyebrow">ONE MATCH. MILLIONS OF MOMENTS.</p><h2>Better together.</h2><p>Share the nerves, celebrate the boundaries, and keep the banter kind. This is your corner of the ground.</p><Leaderboard leaders={leaders} /></aside></div>}

        {activeTab === 'ask' && <div className="ask-wrap"><section className="panel ask-panel"><span className="ask-orb">✳</span><p className="eyebrow">MATCH INTELLIGENCE</p><h2>Ask the match.</h2><p className="panel-copy">Answers are grounded in deliveries and prediction results stored for this match. If it isn't in the scorebook, we'll say so.</p><div className="suggestions">{['What is the current score?', 'Who is the top scorer?', 'Show recent deliveries', 'How is the leaderboard?'].map((text) => <button key={text} onClick={() => setQuestion(text)}>{text} <span>↗</span></button>)}</div><form className="ask-form" onSubmit={askMatch}><label className="sr-only" htmlFor="ask-question">Ask a question about this match</label><input id="ask-question" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask anything about this match…" maxLength={500} required /><button className="button primary" disabled={asking || !question.trim()}>{asking ? 'Checking…' : 'Ask'} <span aria-hidden="true">↑</span></button></form>{answer && <div className="answer-box" role="status"><span className="verified-tag">✓ SCOREBOOK VERIFIED</span><p>{answer}</p></div>}</section></div>}

        <footer className="site-footer"><span>© KRIKBUZZ LIVE</span><span>THE MATCH NEVER STOPS.</span><span>BUILT FOR THE FANS <b>✦</b></span></footer>
      </main>
      {showAuth && <AuthDialog onClose={() => setShowAuth(false)} onAuth={onAuth} />}
    </div>
  );
}

function Leaderboard({ leaders }) {
  return <section className="panel leaderboard"><div className="panel-heading"><div><p className="eyebrow">FAN LEADERBOARD</p><h2>Top predictors</h2></div><span className="trophy">♜</span></div>{leaders.length ? <ol>{leaders.slice(0, 5).map((leader, index) => <li key={leader.user_id}><span className={`rank rank-${index + 1}`}>{String(index + 1).padStart(2, '0')}</span><span className="leader-name">{leader.name}</span><strong>{leader.points}<small> PTS</small></strong></li>)}</ol> : <div className="leader-empty"><span>✦</span><p>Leaderboard standings appear after the first predictions are scored.</p></div>}<div className="points-note"><span>✦</span> Exact call earns 10 points · Adjacent earns 3</div></section>;
}
