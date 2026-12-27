import asyncio
import os
import re
import time
import random

from pathlib import Path
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from typing import Literal

import psycopg
from psycopg.rows import dict_row

from fastapi import (
    FastAPI,
    WebSocket,
    WebSocketDisconnect,
    HTTPException,
    Depends
)

from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from jose import jwt, JWTError

from auth import (
    router as auth_router,
    get_current_user,
    SECRET_KEY,
    ALGORITHM
)


# ==========================================
# CONFIGURATION
# ==========================================

load_dotenv(Path(__file__).resolve().parent / ".env")

DEMO_MATCH_ID = 999
DEMO_PUBLIC_ID = "demo"


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_connection():

    return psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "krikbuzz_live"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
        row_factory=dict_row
    )


# ==========================================
# DATABASE INITIALIZATION
# ==========================================

def initialize_database():

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY,
                team1 VARCHAR(100) NOT NULL,
                team2 VARCHAR(100) NOT NULL,
                team1_score INTEGER DEFAULT 0,
                team1_wickets INTEGER DEFAULT 0,
                overs VARCHAR(10) DEFAULT '0.0',
                run_rate NUMERIC(6,2) DEFAULT 0,
                status VARCHAR(30) DEFAULT 'UPCOMING',
                match_type VARCHAR(100),
                innings INTEGER DEFAULT 1,
                total_overs INTEGER DEFAULT 20,
                target_runs INTEGER
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS balls (
                seq SERIAL PRIMARY KEY,
                match_id INTEGER REFERENCES matches(id),
                over_number INTEGER,
                ball_number INTEGER,
                batsman VARCHAR(100),
                bowler VARCHAR(100),
                runs INTEGER DEFAULT 0,
                wicket BOOLEAN DEFAULT FALSE,
                extras INTEGER DEFAULT 0,
                commentary TEXT,
                legal_ball BOOLEAN DEFAULT TRUE
            )
        """)

        conn.execute("""
            ALTER TABLE balls
            ADD COLUMN IF NOT EXISTS legal_ball BOOLEAN DEFAULT TRUE
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS predictions (
                id SERIAL PRIMARY KEY,
                match_id INTEGER REFERENCES matches(id),
                user_id VARCHAR(50) NOT NULL,
                username VARCHAR(50) NOT NULL,
                target_over INTEGER NOT NULL,
                predicted_bucket VARCHAR(10) NOT NULL,
                points INTEGER DEFAULT 0,
                result VARCHAR(20) DEFAULT 'PENDING',
                UNIQUE(match_id, user_id, target_over)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS over_results (
                id SERIAL PRIMARY KEY,
                match_id INTEGER REFERENCES matches(id),
                over_number INTEGER NOT NULL,
                total_runs INTEGER DEFAULT 0,
                actual_bucket VARCHAR(10),
                UNIQUE(match_id, over_number)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(50) UNIQUE NOT NULL,
                email VARCHAR(150) UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role VARCHAR(20) DEFAULT 'fan',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                id SERIAL PRIMARY KEY,
                match_id INTEGER REFERENCES matches(id),
                user_id INTEGER REFERENCES users(id),
                username VARCHAR(50) NOT NULL,
                text VARCHAR(500) NOT NULL,
                created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_chat_match_created
            ON chat_messages(match_id, created_at)
        """)

        match_count = conn.execute(
            "SELECT COUNT(*) AS total FROM matches"
        ).fetchone()["total"]

        if match_count == 0:

            conn.execute("""
                INSERT INTO matches (
                    id, team1, team2, team1_score,
                    team1_wickets, overs, run_rate,
                    status, match_type, innings,
                    total_overs, target_runs
                )
                VALUES
                (1, 'India', 'Australia', 65, 2, '5.2',
                 12.5, 'LIVE', 'T20 International', 1, 20, NULL),

                (2, 'England', 'South Africa', 0, 0, '0.0',
                 0, 'UPCOMING', 'ODI', 1, 50, NULL)
            """)

        ball_count = conn.execute("""
            SELECT COUNT(*) AS total
            FROM balls
            WHERE match_id = 1
        """).fetchone()["total"]

        if ball_count == 0:

            conn.execute("""
                INSERT INTO balls (
                    match_id, over_number, ball_number,
                    batsman, bowler, runs, wicket,
                    extras, commentary, legal_ball
                )
                VALUES
                (1, 5, 1, 'Virat Kohli', 'Mitchell Starc',
                 4, FALSE, 0,
                 'FOUR! Beautifully timed through the covers.', TRUE),

                (1, 5, 2, 'Virat Kohli', 'Mitchell Starc',
                 1, FALSE, 0,
                 'ONE RUN! Quick single taken.', TRUE)
            """)

        # Check the existing demo match.
        # Never overwrite its score or ball history.

        demo_existing = conn.execute("""
            SELECT *
            FROM matches
            WHERE id = %s
        """, (DEMO_MATCH_ID,)).fetchone()

        if demo_existing is None:

            conn.execute("""
                INSERT INTO matches (
                    id,
                    team1,
                    team2,
                    team1_score,
                    team1_wickets,
                    overs,
                    run_rate,
                    status,
                    match_type,
                    innings,
                    total_overs,
                    target_runs
                )
                VALUES (
                    999,
                    'Krikbuzz XI',
                    'AI Challengers',
                    0,
                    0,
                    '0.0',
                    0,
                    'LIVE',
                    'T20 Demo',
                    1,
                    20,
                    NULL
                )
            """)

        elif (
            demo_existing["team1"] != "Krikbuzz XI"
            or demo_existing["team2"] != "AI Challengers"
        ):

            raise RuntimeError(
                "Database ID 999 is already used by another match. "
                "Please check the matches table before continuing."
            )

        else:

            # Resume the existing demo match.
            # Preserve its score, wickets, overs and ball history.

            conn.execute("""
                UPDATE matches
                SET status = 'LIVE'
                WHERE id = %s
            """, (DEMO_MATCH_ID,))


# ==========================================
# LOAD DATABASE DATA
# ==========================================

matches = []
balls = []
predictions = []
leaderboard = {}
completed_overs = {}


def load_database_data():

    global matches, balls, predictions
    global leaderboard, completed_overs

    with get_connection() as conn:

        match_rows = conn.execute(
            "SELECT * FROM matches ORDER BY id"
        ).fetchall()

        matches = []

        for row in match_rows:

            item = dict(row)
            item["run_rate"] = float(item["run_rate"] or 0)
            matches.append(item)

        ball_rows = conn.execute("""
            SELECT
                seq,
                match_id,
                over_number AS "over",
                ball_number AS ball,
                batsman,
                bowler,
                runs,
                wicket,
                extras,
                commentary,
                legal_ball
            FROM balls
            ORDER BY seq
        """).fetchall()

        balls = [dict(row) for row in ball_rows]

        prediction_rows = conn.execute("""
            SELECT *
            FROM predictions
            ORDER BY id
        """).fetchall()

        predictions = [dict(row) for row in prediction_rows]

        leaderboard = {}

        for prediction in predictions:

            user_id = prediction["user_id"]

            if user_id not in leaderboard:

                leaderboard[user_id] = {
                    "user_id": user_id,
                    "username": prediction["username"],
                    "points": 0
                }

            leaderboard[user_id]["points"] += prediction["points"]

        result_rows = conn.execute(
            "SELECT * FROM over_results"
        ).fetchall()

        completed_overs = {}

        for row in result_rows:

            completed_overs[
                (row["match_id"], row["over_number"])
            ] = row["total_runs"]


# ==========================================
# MATCH ID HELPERS
# ==========================================

def resolve_match_id(match_id):

    if str(match_id).lower() == DEMO_PUBLIC_ID:
        return DEMO_MATCH_ID

    try:
        return int(match_id)

    except (ValueError, TypeError):

        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )


def public_match_id(match_id):

    if match_id == DEMO_MATCH_ID:
        return DEMO_PUBLIC_ID

    return match_id


def public_match_data(match):

    result = dict(match)

    result["id"] = public_match_id(result["id"])

    return result


def public_ball_data(ball):

    result = dict(ball)

    if result.get("match_id") is not None:

        result["match_id"] = public_match_id(
            result["match_id"]
        )

    return result


# ==========================================
# BALL WEBSOCKET MANAGER
# ==========================================

class ConnectionManager:

    def __init__(self):

        self.active_connections = {}
        self.locks = {}

    def get_lock(self, match_id):

        if match_id not in self.locks:
            self.locks[match_id] = asyncio.Lock()

        return self.locks[match_id]

    async def connect(self, websocket, match_id, since):

        await websocket.accept()

        lock = self.get_lock(match_id)

        async with lock:

            with get_connection() as conn:

                missed_balls = conn.execute("""
                    SELECT
                        seq,
                        match_id,
                        over_number AS "over",
                        ball_number AS ball,
                        batsman,
                        bowler,
                        runs,
                        wicket,
                        extras,
                        commentary,
                        legal_ball
                    FROM balls
                    WHERE match_id = %s
                    AND seq > %s
                    ORDER BY seq ASC
                """, (match_id, since)).fetchall()

            for ball in missed_balls:

                await websocket.send_json({
                    "type": "ball",
                    "data": public_ball_data(dict(ball)),
                    "seq": ball["seq"]
                })

            if match_id not in self.active_connections:

                self.active_connections[match_id] = set()

            self.active_connections[match_id].add(websocket)

    async def disconnect(self, websocket, match_id):

        lock = self.get_lock(match_id)

        async with lock:

            if match_id in self.active_connections:

                self.active_connections[match_id].discard(websocket)

    async def broadcast(self, match_id, message):

        lock = self.get_lock(match_id)

        async with lock:

            connections = self.active_connections.get(
                match_id, set()
            )

            for connection in list(connections):

                try:

                    await connection.send_json(message)

                except Exception:

                    connections.discard(connection)


manager = ConnectionManager()


# ==========================================
# CHAT WEBSOCKET MANAGER
# ==========================================

class ChatConnectionManager:

    def __init__(self):

        self.active_connections = defaultdict(set)
        self.lock = asyncio.Lock()

    async def connect(self, websocket, match_id):

        await websocket.accept()

        async with self.lock:

            self.active_connections[match_id].add(websocket)

    async def disconnect(self, websocket, match_id):

        async with self.lock:

            self.active_connections[match_id].discard(websocket)

    async def broadcast(self, match_id, message):

        async with self.lock:

            connections = list(
                self.active_connections[match_id]
            )

            for connection in connections:

                try:

                    await connection.send_json(message)

                except Exception:

                    self.active_connections[match_id].discard(
                        connection
                    )


chat_manager = ChatConnectionManager()


# ==========================================
# SIMULATION LOCKS
# ==========================================

simulation_locks = {}


def get_simulation_lock(match_id):

    if match_id not in simulation_locks:

        simulation_locks[match_id] = asyncio.Lock()

    return simulation_locks[match_id]


# ==========================================
# CHAT RATE LIMITER
# ==========================================

chat_rate_limits = defaultdict(deque)

chat_rate_lock = asyncio.Lock()

CHAT_MAX_MESSAGES = 5
CHAT_WINDOW_SECONDS = 10


async def check_chat_rate_limit(user_id):

    current_time = time.monotonic()

    async with chat_rate_lock:

        user_messages = chat_rate_limits[user_id]

        while (
            user_messages
            and current_time - user_messages[0] >= CHAT_WINDOW_SECONDS
        ):

            user_messages.popleft()

        if len(user_messages) >= CHAT_MAX_MESSAGES:

            raise HTTPException(
                status_code=429,
                detail="Chat limit reached. Please wait before sending another message."
            )

        user_messages.append(current_time)


# ==========================================
# BASIC CHAT MODERATION
# ==========================================

BLOCKED_WORDS = {
    "fuck",
    "fucking",
    "fucked",
    "fucker",
    "shit",
    "shitty",
    "bitch",
    "bastard",
    "asshole",
    "motherfucker",
    "idiot",
    "idiots",
    "stupid",
    "moron",
    "dumbass"
}


def moderate_chat_message(message):

    normalized = message.lower()

    words = re.findall(r"[a-zA-Z]+", normalized)

    for word in words:

        if word in BLOCKED_WORDS:
            return False

    return True


# ==========================================
# REQUEST MODELS
# ==========================================

class BallInput(BaseModel):

    runs: int = Field(default=0, ge=0, le=6)
    wicket: bool = False
    extras: int = Field(default=0, ge=0)
    commentary: str = "Ball delivered"
    legal_ball: bool = True


class PredictionInput(BaseModel):

    user_id: str = Field(
        default="fan1",
        min_length=1,
        max_length=50
    )

    username: str = Field(
        default="CricketFan",
        min_length=1,
        max_length=50
    )

    predicted_bucket: Literal["0-5", "6-10", "11+"]


class ChatInput(BaseModel):

    text: str = Field(
        min_length=1,
        max_length=500
    )


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def get_match(match_id):

    match = next(
        (m for m in matches if m["id"] == match_id),
        None
    )

    if not match:

        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )

    return match


def get_legal_balls(match_id):

    with get_connection() as conn:

        result = conn.execute("""
            SELECT COUNT(*) AS total
            FROM balls
            WHERE match_id = %s
            AND legal_ball = TRUE
        """, (match_id,)).fetchone()

        return result["total"]


def get_run_bucket(runs):

    if runs <= 5:
        return "0-5"

    if runs <= 10:
        return "6-10"

    return "11+"


def calculate_points(predicted, actual):

    buckets = ["0-5", "6-10", "11+"]

    difference = abs(
        buckets.index(predicted) -
        buckets.index(actual)
    )

    if difference == 0:
        return 10

    if difference == 1:
        return 3

    return 0


def get_next_prediction_over(match):

    completed, current_ball = map(
        int,
        match["overs"].split(".")
    )

    if current_ball == 0:
        return completed + 1

    return completed + 2


# ==========================================
# CHAT AUTHENTICATION FOR WEBSOCKET
# ==========================================

def get_websocket_user(token):

    if not token:
        return None

    try:

        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        user_id = int(payload.get("sub"))

        with get_connection() as conn:

            user = conn.execute("""
                SELECT id, username, email, role
                FROM users
                WHERE id = %s
            """, (user_id,)).fetchone()

        if not user:
            return None

        return dict(user)

    except (JWTError, ValueError, TypeError):

        return None


# ==========================================
# SIMULATE BALL CORE
# ==========================================

async def process_delivery(match_id, delivery):

    lock = get_simulation_lock(match_id)

    async with lock:

        match = get_match(match_id)

        is_demo_match = match_id == DEMO_MATCH_ID

        # Normal matches must be LIVE.
        # Demo match is allowed to continue indefinitely.

        if match["status"] != "LIVE" and not is_demo_match:

            raise HTTPException(
                status_code=400,
                detail="Match is not live"
            )

        if match["team1_wickets"] >= 10 and not is_demo_match:

            raise HTTPException(
                status_code=400,
                detail="All wickets have fallen"
            )

        completed, current_ball = map(
            int,
            match["overs"].split(".")
        )

        # Normal matches finish after their allotted overs.
        # Demo match continues beyond 20 overs.

        if (
            completed >= match["total_overs"]
            and not is_demo_match
        ):

            raise HTTPException(
                status_code=400,
                detail="Innings completed"
            )

        # Demo match keeps running.
        # Once it reaches 9 wickets, further wickets are not counted.

        wicket = delivery.wicket

        if is_demo_match and match["team1_wickets"] >= 9:

            wicket = False

        total_runs = delivery.runs + delivery.extras

        new_score = match["team1_score"] + total_runs

        new_wickets = (
            match["team1_wickets"] + 1
            if wicket
            else match["team1_wickets"]
        )

        delivery_over = completed + 1

        if delivery.legal_ball:

            current_ball += 1

        over_finished = current_ball >= 6

        if over_finished:

            displayed_ball = 6

            completed += 1
            current_ball = 0

        else:

            displayed_ball = max(current_ball, 1)

        new_overs = f"{completed}.{current_ball}"

        total_legal_balls = (
            completed * 6 + current_ball
        )

        new_run_rate = (
            round(new_score / (total_legal_balls / 6), 2)
            if total_legal_balls > 0
            else 0
        )

        # Demo match never finishes.
        # Normal matches retain their original completion rules.

        innings_finished = (
            False
            if is_demo_match
            else (
                new_wickets >= 10
                or completed >= match["total_overs"]
            )
        )

        new_status = (
            "LIVE"
            if is_demo_match
            else (
                "COMPLETED"
                if innings_finished
                else "LIVE"
            )
        )

        with get_connection() as conn:

            conn.execute("""
                UPDATE matches
                SET team1_score = %s,
                    team1_wickets = %s,
                    overs = %s,
                    run_rate = %s,
                    status = %s
                WHERE id = %s
            """, (
                new_score,
                new_wickets,
                new_overs,
                new_run_rate,
                new_status,
                match_id
            ))

            inserted_ball = conn.execute("""
                INSERT INTO balls (
                    match_id,
                    over_number,
                    ball_number,
                    batsman,
                    bowler,
                    runs,
                    wicket,
                    extras,
                    commentary,
                    legal_ball
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING seq
            """, (
                match_id,
                delivery_over,
                displayed_ball,
                "Current Batsman",
                "Current Bowler",
                delivery.runs,
                wicket,
                delivery.extras,
                delivery.commentary,
                delivery.legal_ball
            )).fetchone()

            new_ball = {
                "seq": inserted_ball["seq"],
                "match_id": match_id,
                "over": delivery_over,
                "ball": displayed_ball,
                "batsman": "Current Batsman",
                "bowler": "Current Bowler",
                "runs": delivery.runs,
                "wicket": wicket,
                "extras": delivery.extras,
                "commentary": delivery.commentary,
                "legal_ball": delivery.legal_ball
            }

        # Update in-memory match data.

        match["team1_score"] = new_score
        match["team1_wickets"] = new_wickets
        match["overs"] = new_overs
        match["run_rate"] = new_run_rate
        match["status"] = new_status

        balls.append(new_ball)

        # Broadcast every new delivery to connected fans.

        await manager.broadcast(
            match_id,
            {
                "type": "ball",
                "seq": new_ball["seq"],
                "data": public_ball_data(new_ball)
            }
        )

        # Complete the over and score predictions.

        if over_finished:

            await complete_over(
                match_id,
                delivery_over
            )

        return {
            "message": "Ball simulated successfully",
            "updated_score": public_match_data(match),
            "delivery": public_ball_data(new_ball),
            "over_completed": over_finished,
            "innings_completed": innings_finished
        }


# ==========================================
# AUTOMATIC DEMO SIMULATOR
# ==========================================

async def automatic_simulator():

    print("Krikbuzz automatic demo simulator started!")

    while True:

        try:

            await asyncio.sleep(3)

            match = get_match(DEMO_MATCH_ID)

            # Demo is continuously live.
            # Recover its status if it was changed elsewhere.

            if match["status"] != "LIVE":

                with get_connection() as conn:

                    conn.execute("""
                        UPDATE matches
                        SET status = 'LIVE'
                        WHERE id = %s
                    """, (DEMO_MATCH_ID,))

                match["status"] = "LIVE"

            runs = random.choices(
                [0, 1, 2, 3, 4, 6],
                weights=[25, 30, 12, 3, 20, 10],
                k=1
            )[0]

            wicket = random.random() < 0.045

            delivery = BallInput(
                runs=runs,
                wicket=wicket,
                extras=0,
                legal_ball=True,
                commentary=(
                    "WICKET! The batter is dismissed!"
                    if wicket
                    else (
                        "SIX! Massive hit over the boundary!"
                        if runs == 6
                        else (
                            "FOUR! Beautiful boundary!"
                            if runs == 4
                            else (
                                "Dot ball. Excellent bowling!"
                                if runs == 0
                                else f"{runs} run(s) taken."
                            )
                        )
                    )
                )
            )

            result = await process_delivery(
                DEMO_MATCH_ID,
                delivery
            )

            print(
                "Demo delivery:",
                result["updated_score"]["team1_score"],
                "/",
                result["updated_score"]["team1_wickets"],
                "Overs:",
                result["updated_score"]["overs"]
            )

        except asyncio.CancelledError:

            print("Demo simulator stopped.")
            raise

        except Exception as error:

            print("Demo simulator error:", error)

            await asyncio.sleep(3)


# ==========================================
# FASTAPI APPLICATION
# ==========================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    initialize_database()
    load_database_data()

    print("Krikbuzz Live PostgreSQL database connected!")
    print("Fan Chat database initialized!")
    print("Demo match initialized!")

    simulator_task = asyncio.create_task(
        automatic_simulator()
    )

    try:

        yield

    finally:

        simulator_task.cancel()

        try:

            await simulator_task

        except asyncio.CancelledError:

            pass


app = FastAPI(
    title="Krikbuzz Live API",
    description="Real-Time Cricket Match Centre with AI",
    version="4.0.0",
    lifespan=lifespan
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


app.include_router(auth_router)


# ==========================================
# HOME
# ==========================================

@app.get("/")
def home():

    return {
        "message": "Welcome to Krikbuzz Live!",
        "status": "Running",
        "version": "4.0.0"
    }


# ==========================================
# HEALTH
# ==========================================

@app.get("/api/health")
def health():

    try:

        with get_connection() as conn:

            conn.execute("SELECT 1")

        return {"status": "ok"}

    except Exception:

        raise HTTPException(
            status_code=503,
            detail="Database connection failed"
        )


# ==========================================
# GET MATCHES
# ==========================================

@app.get("/api/matches")
def get_matches():

    public_matches = [
        public_match_data(match)
        for match in matches
    ]

    return {
        "matches": public_matches,
        "total": len(public_matches)
    }


# ==========================================
# GET BALL HISTORY
# ==========================================

@app.get("/api/matches/{match_id}/balls")
def get_balls(match_id: str, since: int = 0):

    internal_id = resolve_match_id(match_id)

    get_match(internal_id)

    with get_connection() as conn:

        match_balls = conn.execute("""
            SELECT
                seq,
                match_id,
                over_number AS "over",
                ball_number AS ball,
                batsman,
                bowler,
                runs,
                wicket,
                extras,
                commentary,
                legal_ball
            FROM balls
            WHERE match_id = %s
            AND seq > %s
            ORDER BY seq ASC
        """, (internal_id, since)).fetchall()

    return {
        "balls": [
            public_ball_data(dict(ball))
            for ball in match_balls
        ]
    }


# ==========================================
# BALL WEBSOCKET
# ==========================================

@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    matchId: str,
    since: int = 0
):

    internal_id = resolve_match_id(matchId)

    try:

        get_match(internal_id)

    except HTTPException:

        await websocket.close(code=1008)
        return

    await manager.connect(
        websocket,
        internal_id,
        since
    )

    try:

        while True:

            await websocket.receive_text()

    except WebSocketDisconnect:

        await manager.disconnect(
            websocket,
            internal_id
        )


# ==========================================
# FAN CHAT - GET HISTORY
# ==========================================

@app.get("/api/matches/{match_id}/chat")
def get_chat_history(
    match_id: str,
    limit: int = 50,
    current_user: dict = Depends(get_current_user)
):

    internal_id = resolve_match_id(match_id)

    get_match(internal_id)

    limit = max(1, min(limit, 100))

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                id,
                match_id,
                user_id,
                username,
                text,
                created_at
            FROM chat_messages
            WHERE match_id = %s
            ORDER BY id DESC
            LIMIT %s
        """, (
            internal_id,
            limit
        )).fetchall()

    messages = []

    for row in reversed(rows):

        message = dict(row)

        message["match_id"] = public_match_id(
            message["match_id"]
        )

        messages.append(message)

    return {
        "messages": messages,
        "total": len(messages)
    }


# ==========================================
# FAN CHAT - SEND MESSAGE
# ==========================================

@app.post("/api/matches/{match_id}/chat")
async def send_chat_message(
    match_id: str,
    data: ChatInput,
    current_user: dict = Depends(get_current_user)
):

    internal_id = resolve_match_id(match_id)

    get_match(internal_id)

    message_text = data.text.strip()

    if not message_text:

        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    if not moderate_chat_message(message_text):

        raise HTTPException(
            status_code=422,
            detail="Your message was blocked by chat moderation."
        )

    await check_chat_rate_limit(
        current_user["id"]
    )

    with get_connection() as conn:

        saved_message = conn.execute("""
            INSERT INTO chat_messages (
                match_id,
                user_id,
                username,
                text
            )
            VALUES (%s, %s, %s, %s)
            RETURNING
                id,
                match_id,
                user_id,
                username,
                text,
                created_at
        """, (
            internal_id,
            current_user["id"],
            current_user["username"],
            message_text
        )).fetchone()

    saved_message = dict(saved_message)

    saved_message["match_id"] = public_match_id(
        saved_message["match_id"]
    )

    await chat_manager.broadcast(
        internal_id,
        {
            "type": "chat",
            "data": saved_message
        }
    )

    return {
        "message": "Chat message sent successfully",
        "chat": saved_message
    }


# ==========================================
# FAN CHAT WEBSOCKET
# ==========================================

@app.websocket("/ws/chat")
async def chat_websocket(
    websocket: WebSocket,
    matchId: str,
    token: str = ""
):

    current_user = get_websocket_user(token)

    if not current_user:

        await websocket.close(code=1008)
        return

    internal_id = resolve_match_id(matchId)

    try:

        get_match(internal_id)

    except HTTPException:

        await websocket.close(code=1008)
        return

    await chat_manager.connect(
        websocket,
        internal_id
    )

    try:

        while True:

            await websocket.receive_text()

    except WebSocketDisconnect:

        await chat_manager.disconnect(
            websocket,
            internal_id
        )


# ==========================================
# MATCH INSIGHTS
# ==========================================

@app.get("/api/matches/{match_id}/insights")
def get_match_insights(match_id: str):

    internal_id = resolve_match_id(match_id)

    match = get_match(internal_id)

    match_balls = [
        ball for ball in balls
        if ball["match_id"] == internal_id
    ]

    recent_balls = match_balls[-12:]

    recent_runs = sum(
        ball["runs"] + ball["extras"]
        for ball in recent_balls
    )

    recent_wickets = sum(
        1 for ball in recent_balls
        if ball["wicket"]
    )

    legal_balls = get_legal_balls(internal_id)

    current_run_rate = (
        round(match["team1_score"] / (legal_balls / 6), 2)
        if legal_balls > 0
        else 0
    )

    projected_score = round(
        current_run_rate * match["total_overs"]
    )

    wickets_remaining = max(
        0, 10 - match["team1_wickets"]
    )

    insights = [

        {
            "category": "Scoring Performance",
            "status": "GOOD" if current_run_rate >= 7 else "MODERATE",
            "message": f"Current run rate is {current_run_rate}."
        },

        {
            "category": "Wicket Analysis",
            "status": "WARNING" if match["team1_wickets"] >= 7 else "STABLE",
            "message": f"{wickets_remaining} wickets remaining."
        },

        {
            "category": "Match Momentum",
            "status": "HIGH" if recent_runs >= 20 else "MODERATE",
            "message": f"{recent_runs} runs scored in recent recorded deliveries."
        },

        {
            "category": "Recent Wickets",
            "status": "WARNING" if recent_wickets > 0 else "STABLE",
            "message": f"{recent_wickets} recent wickets."
        },

        {
            "category": "Projected Score",
            "status": "GOOD",
            "message": f"Projected score: {projected_score}."
        }
    ]

    return {
        "match_id": public_match_id(internal_id),
        "match": f"{match['team1']} vs {match['team2']}",
        "score": f"{match['team1_score']}/{match['team1_wickets']}",
        "overs": match["overs"],
        "run_rate": current_run_rate,
        "projected_score": projected_score,
        "recent_runs": recent_runs,
        "recent_wickets": recent_wickets,
        "insights": insights,
        "engine": "Rule-Based Cricket Intelligence Engine"
    }


# ==========================================
# SUBMIT PREDICTION
# ==========================================

@app.post("/api/matches/{match_id}/predictions")
def submit_prediction(
    match_id: str,
    prediction: PredictionInput
):

    internal_id = resolve_match_id(match_id)

    match = get_match(internal_id)

    if match["status"] != "LIVE":

        raise HTTPException(
            status_code=400,
            detail="Match is not live"
        )

    target_over = get_next_prediction_over(match)

    with get_connection() as conn:

        existing = conn.execute("""
            SELECT id
            FROM predictions
            WHERE match_id = %s
            AND user_id = %s
            AND target_over = %s
        """, (
            internal_id,
            prediction.user_id,
            target_over
        )).fetchone()

        if existing:

            raise HTTPException(
                status_code=400,
                detail="You have already predicted this over"
            )

        new_prediction = conn.execute("""
            INSERT INTO predictions (
                match_id,
                user_id,
                username,
                target_over,
                predicted_bucket,
                points,
                result
            )
            VALUES (%s, %s, %s, %s, %s, 0, 'PENDING')
            RETURNING *
        """, (
            internal_id,
            prediction.user_id,
            prediction.username,
            target_over,
            prediction.predicted_bucket
        )).fetchone()

    new_prediction = dict(new_prediction)

    new_prediction["match_id"] = public_match_id(
        new_prediction["match_id"]
    )

    predictions.append(dict(new_prediction))

    return {
        "message": "Prediction submitted successfully",
        "prediction": new_prediction,
        "locked_over": target_over
    }


# ==========================================
# GET PREDICTIONS
# ==========================================

@app.get("/api/matches/{match_id}/predictions")
def get_predictions(match_id: str):

    internal_id = resolve_match_id(match_id)

    get_match(internal_id)

    match_predictions = []

    for prediction in predictions:

        if prediction["match_id"] == internal_id:

            item = dict(prediction)

            item["match_id"] = public_match_id(
                item["match_id"]
            )

            match_predictions.append(item)

    return {
        "predictions": match_predictions,
        "total": len(match_predictions)
    }


# ==========================================
# LEADERBOARD
# ==========================================

@app.get("/api/matches/{match_id}/leaderboard")
def get_leaderboard(match_id: str):

    internal_id = resolve_match_id(match_id)

    get_match(internal_id)

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                user_id,
                username,
                SUM(points) AS points
            FROM predictions
            WHERE match_id = %s
            GROUP BY user_id, username
            ORDER BY points DESC, username ASC
        """, (internal_id,)).fetchall()

    rankings = []

    for row in rows:

        rankings.append({
            "user_id": row["user_id"],
            "username": row["username"],
            "points": int(row["points"] or 0)
        })

    return {
        "leaderboard": rankings
    }


# ==========================================
# COMPLETE OVER
# ==========================================

async def complete_over(match_id: int, over_number: int):

    with get_connection() as conn:

        total_runs = conn.execute("""
            SELECT COALESCE(SUM(runs + extras), 0) AS total
            FROM balls
            WHERE match_id = %s
            AND over_number = %s
        """, (
            match_id,
            over_number
        )).fetchone()["total"]

        actual_bucket = get_run_bucket(total_runs)

        conn.execute("""
            INSERT INTO over_results (
                match_id,
                over_number,
                total_runs,
                actual_bucket
            )
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (match_id, over_number)
            DO UPDATE SET
                total_runs = EXCLUDED.total_runs,
                actual_bucket = EXCLUDED.actual_bucket
        """, (
            match_id,
            over_number,
            total_runs,
            actual_bucket
        ))

        pending = conn.execute("""
            SELECT *
            FROM predictions
            WHERE match_id = %s
            AND target_over = %s
            AND result = 'PENDING'
        """, (
            match_id,
            over_number
        )).fetchall()

        for prediction in pending:

            points = calculate_points(
                prediction["predicted_bucket"],
                actual_bucket
            )

            conn.execute("""
                UPDATE predictions
                SET points = %s,
                    result = 'COMPLETED'
                WHERE id = %s
            """, (
                points,
                prediction["id"]
            ))

            for stored in predictions:

                if stored["id"] == prediction["id"]:

                    stored["points"] = points
                    stored["result"] = "COMPLETED"
                    break

    await manager.broadcast(
        match_id,
        {
            "type": "over_result",
            "data": {
                "over": over_number,
                "total_runs": total_runs,
                "actual_bucket": actual_bucket
            }
        }
    )


# ==========================================
# MANUAL BALL SIMULATION API
# ==========================================

@app.post("/api/matches/{match_id}/simulate")
async def simulate_ball(
    match_id: str,
    delivery: BallInput
):

    internal_id = resolve_match_id(match_id)

    return await process_delivery(
        internal_id,
        delivery
    )