from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal

app = FastAPI(
    title="Krikbuzz Live API",
    description="Real-Time Cricket Match Centre with AI",
    version="3.5.0"
)

# ==========================================
# CORS CONFIGURATION
# ==========================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# SAMPLE MATCH DATA
# ==========================================

matches = [
    {
        "id": 1,
        "team1": "India",
        "team2": "Australia",
        "team1_score": 65,
        "team1_wickets": 2,
        "overs": "5.2",
        "run_rate": 12.5,
        "status": "LIVE",
        "match_type": "T20 International",
        "innings": 1,
        "total_overs": 20,
        "target_runs": None
    },
    {
        "id": 2,
        "team1": "England",
        "team2": "South Africa",
        "team1_score": 0,
        "team1_wickets": 0,
        "overs": "0.0",
        "run_rate": 0,
        "status": "UPCOMING",
        "match_type": "ODI",
        "innings": 1,
        "total_overs": 50,
        "target_runs": None
    }
]

# ==========================================
# BALL HISTORY
# ==========================================

balls = [
    {
        "seq": 1,
        "match_id": 1,
        "over": 5,
        "ball": 1,
        "batsman": "Virat Kohli",
        "bowler": "Mitchell Starc",
        "runs": 4,
        "wicket": False,
        "extras": 0,
        "commentary": "FOUR! Beautifully timed through the covers."
    },
    {
        "seq": 2,
        "match_id": 1,
        "over": 5,
        "ball": 2,
        "batsman": "Virat Kohli",
        "bowler": "Mitchell Starc",
        "runs": 1,
        "wicket": False,
        "extras": 0,
        "commentary": "ONE RUN! Quick single taken."
    }
]

# ==========================================
# PREDICTION STORAGE
# ==========================================

predictions = []
leaderboard = {}
completed_overs = {}
next_prediction_id = 1

# ==========================================
# WEBSOCKET CONNECTION MANAGER
# ==========================================

class ConnectionManager:

    def __init__(self):
        self.active_connections = {}

    async def connect(self, websocket: WebSocket, match_id: int):
        await websocket.accept()

        if match_id not in self.active_connections:
            self.active_connections[match_id] = set()

        self.active_connections[match_id].add(websocket)

    def disconnect(self, websocket: WebSocket, match_id: int):
        if match_id in self.active_connections:
            self.active_connections[match_id].discard(websocket)

    async def broadcast(self, match_id: int, message: dict):
        connections = self.active_connections.get(match_id, set())

        for connection in list(connections):
            try:
                await connection.send_json(message)
            except Exception:
                self.disconnect(connection, match_id)


manager = ConnectionManager()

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
    user_id: str = Field(default="fan1", min_length=1, max_length=50)
    username: str = Field(default="CricketFan", min_length=1, max_length=50)
    predicted_bucket: Literal["0-5", "6-10", "11+"]


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def get_match(match_id: int):
    match = next(
        (m for m in matches if m["id"] == match_id),
        None
    )

    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    return match


def get_next_prediction_over(match):
    completed, current_ball = map(int, match["overs"].split("."))

    if current_ball == 0:
        return completed + 1

    return completed + 2


def get_run_bucket(runs):
    if runs <= 5:
        return "0-5"

    if runs <= 10:
        return "6-10"

    return "11+"


def calculate_points(predicted, actual):
    buckets = ["0-5", "6-10", "11+"]

    difference = abs(
        buckets.index(predicted) - buckets.index(actual)
    )

    if difference == 0:
        return 10

    if difference == 1:
        return 3

    return 0


def get_legal_balls(match):
    completed, current_ball = map(
        int,
        match["overs"].split(".")
    )

    return completed * 6 + current_ball


# ==========================================
# ADVANCED AI MATCH INSIGHTS ENGINE
# ==========================================

def generate_match_insights(match_id: int):

    match = get_match(match_id)

    match_balls = [
        ball for ball in balls
        if ball["match_id"] == match_id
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

    total_runs = match["team1_score"]
    wickets = match["team1_wickets"]

    completed, current_ball = map(
        int,
        match["overs"].split(".")
    )

    legal_balls = get_legal_balls(match)

    total_overs = match["total_overs"]
    total_available_balls = total_overs * 6

    balls_remaining = max(
        0,
        total_available_balls - legal_balls
    )

    overs_remaining = round(
        balls_remaining / 6,
        2
    )

    wickets_remaining = max(
        0,
        10 - wickets
    )

    # Calculate current run rate

    if legal_balls > 0:
        current_run_rate = round(
            total_runs / (legal_balls / 6),
            2
        )
    else:
        current_run_rate = 0

    # Calculate projected final score

    projected_score = round(
        current_run_rate * total_overs
    )

    # Calculate match situation

    insights = []

    # --------------------------------------
    # 1. SCORING PERFORMANCE
    # --------------------------------------

    if current_run_rate >= 10:
        insights.append({
            "category": "Scoring Performance",
            "status": "EXCELLENT",
            "message": (
                f"{match['team1']} are scoring quickly "
                f"at {current_run_rate} runs per over."
            )
        })

    elif current_run_rate >= 7:
        insights.append({
            "category": "Scoring Performance",
            "status": "GOOD",
            "message": (
                f"{match['team1']} are maintaining a "
                f"steady scoring rate of {current_run_rate}."
            )
        })

    else:
        insights.append({
            "category": "Scoring Performance",
            "status": "SLOW",
            "message": (
                f"{match['team1']} need to improve "
                "their scoring rate."
            )
        })

    # --------------------------------------
    # 2. WICKET ANALYSIS
    # --------------------------------------

    if wickets >= 7:
        wicket_status = "WARNING"
        wicket_message = (
            "Several wickets have fallen. "
            "The batting team should protect its remaining wickets."
        )

    elif wickets >= 4:
        wicket_status = "MODERATE"
        wicket_message = (
            "The batting team has lost some wickets. "
            "Building a partnership is important."
        )

    else:
        wicket_status = "STABLE"
        wicket_message = (
            "The batting team has wickets available "
            "to build a strong innings."
        )

    insights.append({
        "category": "Wicket Analysis",
        "status": wicket_status,
        "message": wicket_message
    })

    # --------------------------------------
    # 3. MATCH MOMENTUM
    # --------------------------------------

    if recent_runs >= 20:
        momentum = "HIGH"
        momentum_message = (
            "Strong recent scoring momentum. "
            "The batting team is finding scoring opportunities."
        )

    elif recent_runs >= 10:
        momentum = "MODERATE"
        momentum_message = (
            "Moderate scoring momentum in recent deliveries."
        )

    else:
        momentum = "LOW"
        momentum_message = (
            "Recent scoring has been limited. "
            "The batting team may need to find scoring opportunities."
        )

    insights.append({
        "category": "Match Momentum",
        "status": momentum,
        "message": momentum_message
    })

    # --------------------------------------
    # 4. RECENT WICKET ANALYSIS
    # --------------------------------------

    if recent_wickets > 0:
        insights.append({
            "category": "Recent Wickets",
            "status": "WARNING",
            "message": (
                f"{recent_wickets} wicket(s) fell in the "
                "recent recorded deliveries."
            )
        })

    else:
        insights.append({
            "category": "Recent Wickets",
            "status": "STABLE",
            "message": (
                "No wickets fell in the recent recorded deliveries."
            )
        })

    # --------------------------------------
    # 5. RUN RATE ANALYSIS
    # --------------------------------------

    if current_run_rate >= 10:
        run_rate_status = "EXCELLENT"
        run_rate_message = (
            "The current scoring rate is above 10 runs per over."
        )

    elif current_run_rate >= 7:
        run_rate_status = "GOOD"
        run_rate_message = (
            "The current scoring rate is within a steady range."
        )

    else:
        run_rate_status = "MODERATE"
        run_rate_message = (
            "The team may need to increase its scoring rate."
        )

    insights.append({
        "category": "Run Rate Analysis",
        "status": run_rate_status,
        "message": run_rate_message
    })

    # --------------------------------------
    # 6. PROJECTED SCORE ANALYSIS
    # --------------------------------------

    insights.append({
        "category": "Projected Score",
        "status": "GOOD" if projected_score >= 150 else "MODERATE",
        "message": (
            f"At the current scoring rate, "
            f"{match['team1']} could reach approximately "
            f"{projected_score} runs in {total_overs} overs."
        )
    })

    # --------------------------------------
    # 7. MATCH SITUATION ANALYSIS
    # --------------------------------------

    if wickets_remaining <= 3:
        situation_status = "WARNING"
        situation_message = (
            f"Only {wickets_remaining} wickets remain. "
            "The batting team needs to manage its remaining resources carefully."
        )

    elif wickets_remaining <= 6:
        situation_status = "MODERATE"
        situation_message = (
            f"{wickets_remaining} wickets remain with "
            f"{overs_remaining} overs left."
        )

    else:
        situation_status = "STABLE"
        situation_message = (
            f"The team has {wickets_remaining} wickets available "
            f"and {overs_remaining} overs remaining."
        )

    insights.append({
        "category": "Match Situation",
        "status": situation_status,
        "message": situation_message
    })

    # --------------------------------------
    # 8. REQUIRED RUN RATE ANALYSIS
    # --------------------------------------

    target_runs = match.get("target_runs")

    required_run_rate = None

    if target_runs is not None:

        runs_needed = max(
            0,
            target_runs - total_runs
        )

        if balls_remaining > 0:
            required_run_rate = round(
                runs_needed / (balls_remaining / 6),
                2
            )

        if runs_needed == 0:
            required_status = "EXCELLENT"
            required_message = (
                f"{match['team1']} have already reached the target."
            )

        elif balls_remaining == 0:
            required_status = "WARNING"
            required_message = (
                "No legal balls remain to chase the target."
            )

        elif required_run_rate <= current_run_rate:
            required_status = "GOOD"
            required_message = (
                f"{runs_needed} runs are needed from "
                f"{balls_remaining} balls. "
                f"Required run rate: {required_run_rate}."
            )

        else:
            required_status = "WARNING"
            required_message = (
                f"{runs_needed} runs are needed from "
                f"{balls_remaining} balls. "
                f"Required run rate: {required_run_rate}."
            )

    else:
        required_status = "NEUTRAL"
        required_message = (
            "Required run rate will be available when "
            "a second-innings target is provided."
        )

    insights.append({
        "category": "Required Run Rate",
        "status": required_status,
        "message": required_message
    })

    return {
        "match_id": match_id,
        "match": f"{match['team1']} vs {match['team2']}",
        "score": f"{total_runs}/{wickets}",
        "overs": match["overs"],
        "run_rate": current_run_rate,
        "projected_score": projected_score,
        "total_overs": total_overs,
        "balls_remaining": balls_remaining,
        "overs_remaining": overs_remaining,
        "wickets_remaining": wickets_remaining,
        "target_runs": target_runs,
        "required_run_rate": required_run_rate,
        "recent_runs": recent_runs,
        "recent_wickets": recent_wickets,
        "recent_deliveries_analyzed": len(recent_balls),
        "momentum": momentum,
        "insights": insights,
        "engine": "Rule-Based Cricket Intelligence Engine"
    }


# ==========================================
# HOME
# ==========================================

@app.get("/")
def home():
    return {
        "message": "Welcome to Krikbuzz Live!",
        "status": "Running",
        "version": "3.5.0"
    }


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/api/health")
def health():
    return {"status": "ok"}


# ==========================================
# GET MATCHES
# ==========================================

@app.get("/api/matches")
def get_matches():
    return {
        "matches": matches,
        "total": len(matches)
    }


# ==========================================
# GET BALL HISTORY
# ==========================================

@app.get("/api/matches/{match_id}/balls")
def get_balls(match_id: int, since: int = 0):
    get_match(match_id)

    match_balls = [
        ball for ball in balls
        if ball["match_id"] == match_id
        and ball["seq"] > since
    ]

    return {
        "match_id": match_id,
        "total_balls": len(match_balls),
        "balls": match_balls
    }


# ==========================================
# AI MATCH INSIGHTS API
# ==========================================

@app.get("/api/matches/{match_id}/insights")
def get_match_insights(match_id: int):
    return generate_match_insights(match_id)


# ==========================================
# WEBSOCKET LIVE UPDATES
# ==========================================

@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    matchId: int,
    since: int = 0
):
    await manager.connect(websocket, matchId)

    try:
        missed_balls = [
            ball for ball in balls
            if ball["match_id"] == matchId
            and ball["seq"] > since
        ]

        for ball in missed_balls:
            await websocket.send_json({
                "type": "ball_update",
                "data": ball
            })

        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        manager.disconnect(websocket, matchId)


# ==========================================
# SUBMIT OVER PREDICTION
# ==========================================

@app.post("/api/matches/{match_id}/predictions")
def submit_prediction(
    match_id: int,
    prediction: PredictionInput
):
    global next_prediction_id

    match = get_match(match_id)

    if match["status"] != "LIVE":
        raise HTTPException(
            status_code=400,
            detail="Match is not live"
        )

    target_over = get_next_prediction_over(match)

    existing = next(
        (
            p for p in predictions
            if p["match_id"] == match_id
            and p["user_id"] == prediction.user_id
            and p["target_over"] == target_over
        ),
        None
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail="You have already predicted this over"
        )

    new_prediction = {
        "id": next_prediction_id,
        "match_id": match_id,
        "user_id": prediction.user_id,
        "username": prediction.username,
        "target_over": target_over,
        "predicted_bucket": prediction.predicted_bucket,
        "points": 0,
        "result": "PENDING"
    }

    next_prediction_id += 1
    predictions.append(new_prediction)

    if prediction.user_id not in leaderboard:
        leaderboard[prediction.user_id] = {
            "user_id": prediction.user_id,
            "username": prediction.username,
            "points": 0
        }

    return {
        "message": "Prediction submitted successfully",
        "prediction": new_prediction,
        "locked_over": target_over
    }


# ==========================================
# GET PREDICTIONS
# ==========================================

@app.get("/api/matches/{match_id}/predictions")
def get_predictions(match_id: int):
    get_match(match_id)

    match_predictions = [
        p for p in predictions
        if p["match_id"] == match_id
    ]

    return {
        "predictions": match_predictions,
        "total": len(match_predictions)
    }


# ==========================================
# GET LEADERBOARD
# ==========================================

@app.get("/api/matches/{match_id}/leaderboard")
def get_leaderboard(match_id: int):
    get_match(match_id)

    rankings = sorted(
        leaderboard.values(),
        key=lambda user: user["points"],
        reverse=True
    )

    return {"leaderboard": rankings}


# ==========================================
# COMPLETE OVER AND AWARD POINTS
# ==========================================

async def complete_over(match_id: int, over_number: int):

    total_runs = completed_overs.get(
        (match_id, over_number),
        0
    )

    actual_bucket = get_run_bucket(total_runs)

    for prediction in predictions:

        if (
            prediction["match_id"] == match_id
            and prediction["target_over"] == over_number
            and prediction["result"] == "PENDING"
        ):

            points = calculate_points(
                prediction["predicted_bucket"],
                actual_bucket
            )

            prediction["points"] = points
            prediction["result"] = "COMPLETED"

            if prediction["user_id"] in leaderboard:
                leaderboard[prediction["user_id"]]["points"] += points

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
# SIMULATE BALL
# ==========================================

@app.post("/api/matches/{match_id}/simulate")
async def simulate_ball(match_id: int, delivery: BallInput):

    match = get_match(match_id)

    if match["status"] != "LIVE":
        raise HTTPException(
            status_code=400,
            detail="Match is not live"
        )

    if match["team1_wickets"] >= 10:
        raise HTTPException(
            status_code=400,
            detail="All wickets have fallen"
        )

    completed, current_ball = map(
        int,
        match["overs"].split(".")
    )

    if completed >= match["total_overs"]:
        raise HTTPException(
            status_code=400,
            detail="Innings completed"
        )

    # CORRECTED: Assign runs to the current displayed over.
    delivery_over = completed

    total_runs = delivery.runs + delivery.extras

    match["team1_score"] += total_runs

    if delivery.wicket:
        match["team1_wickets"] += 1

    completed_overs[(match_id, delivery_over)] = (
        completed_overs.get(
            (match_id, delivery_over),
            0
        ) + total_runs
    )

    if delivery.legal_ball:
        current_ball += 1

    over_finished = current_ball >= 6

    displayed_over = completed

    if over_finished:
        displayed_ball = 6
        completed += 1
        current_ball = 0
    else:
        displayed_ball = current_ball

    match["overs"] = f"{completed}.{current_ball}"

    total_legal_balls = completed * 6 + current_ball

    if total_legal_balls > 0:
        match["run_rate"] = round(
            match["team1_score"] / (total_legal_balls / 6),
            2
        )

    previous_seq = max(
        (
            b["seq"] for b in balls
            if b["match_id"] == match_id
        ),
        default=0
    )

    new_ball = {
        "seq": previous_seq + 1,
        "match_id": match_id,
        "over": displayed_over,
        "ball": displayed_ball,
        "batsman": "Current Batsman",
        "bowler": "Current Bowler",
        "runs": delivery.runs,
        "wicket": delivery.wicket,
        "extras": delivery.extras,
        "commentary": delivery.commentary
    }

    balls.append(new_ball)

    await manager.broadcast(
        match_id,
        {
            "type": "ball_update",
            "data": new_ball
        }
    )

    if over_finished:
        await complete_over(
            match_id,
            delivery_over
        )

    return {
        "message": "Ball simulated successfully",
        "updated_score": match,
        "delivery": new_ball,
        "over_completed": over_finished
    }