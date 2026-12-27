import json
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.config import get_settings
from ..core.db import get_db
from ..core.errors import DomainError
from ..models import Address, Conversation, Dish, Message, User
from ..schemas.api import *
from ..services import (alternatives, auth, cart as cart_svc, catalog, favorites, guardrails, language, notifications, orders,
                        preferences, recommendations, voice)
from .deps import current_user

router = APIRouter(prefix="/api")


def user_out(u: User) -> dict:
    a = next((x for x in u.addresses if x.is_default), None)
    return {"id": u.id, "email": u.email, "name": u.name, "diet": u.diet, "allergens": u.allergens, "city": u.city,
            "default_budget": u.default_budget, "language": u.language,
            "address": {"id": a.id, "label": a.label, "line1": a.line1, "city": a.city} if a else None}


@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/auth/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    u = auth.create_user(db, body.email, body.password, body.name, body.diet, body.allergens, body.city, body.default_budget)
    return {"token": auth.create_token(u.id), "user": user_out(u)}


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not auth.verify_password(body.password, u.password_hash):
        raise DomainError("BAD_CREDENTIALS", "Invalid email or password", 401)
    return {"token": auth.create_token(u.id), "user": user_out(u)}


@router.post("/eval/token")
def eval_token(body: EvalTokenIn, db: Session = Depends(get_db)):
    """Evaluation contract: fresh user per call, returns a bearer token valid for REST and /mcp."""
    if not get_settings().enable_eval_token:
        raise DomainError("DISABLED", "Eval token endpoint disabled", 404)
    u = auth.create_eval_user(db, body.diet, body.allergens, body.city, body.budget)
    return {"token": auth.create_token(u.id)}


@router.get("/me")
def me(u: User = Depends(current_user)):
    return user_out(u)


@router.patch("/me")
def update_me(body: ProfileIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.diet is not None:
        d = guardrails.normalize_diet(body.diet)
        if d not in guardrails.DIETS:
            raise DomainError("INVALID_DIET", f"diet must be one of {guardrails.DIETS}", 422)
        u.diet = d
    if body.allergens is not None:
        u.allergens = guardrails.normalize_allergens(body.allergens)
    if body.language is not None:
        if body.language not in language.LANGUAGES:
            raise DomainError("INVALID_LANGUAGE", f"language must be one of {list(language.LANGUAGES)}", 422)
        u.language = body.language
    if body.name is not None:
        u.name = body.name
    if body.default_budget is not None:
        u.default_budget = body.default_budget
    if body.city is not None and body.city != u.city:
        u.city = body.city
        auth.add_default_address(db, u, body.city)
    if any(v is not None for v in (body.diet, body.allergens, body.name, body.default_budget, body.city)):
        cart = cart_svc.get_cart(db, u)  # commerce-relevant profile changed: outstanding confirmations are void
        cart_svc._touch(db, u, cart)     # (a language-only change must not invalidate a pending preview)
    db.commit()
    return user_out(u)


@router.get("/addresses")
def addresses(u: User = Depends(current_user)):
    return [{"id": a.id, "label": a.label, "line1": a.line1, "city": a.city, "is_default": a.is_default} for a in u.addresses]


@router.post("/addresses", status_code=201)
def add_address(body: AddressIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    a = auth.add_default_address(db, u, body.city, body.line1)
    a.label = body.label
    u.city = body.city
    db.commit()
    return {"id": a.id, "label": a.label, "line1": a.line1, "city": a.city, "is_default": True}


@router.get("/restaurants")
def restaurants(query: str | None = None, cuisine: str | None = None, city: str | None = None, min_rating: float | None = None,
                max_price: int | None = None, max_eta: int | None = None, min_spice: int | None = None, veg_only: bool = False,
                include_closed: bool = False, limit: int = 20, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return catalog.search_restaurants(db, u, query=query, cuisine=cuisine, city=city, min_rating=min_rating, max_price=max_price,
                                      max_eta=max_eta, min_spice=min_spice, veg_only=veg_only, include_closed=include_closed,
                                      limit=min(limit, 50))


@router.get("/restaurants/{rid}/menu")
def menu(rid: str, query: str | None = None, max_price: int | None = None, min_spice: int | None = None,
         max_spice: int | None = None, max_eta: int | None = None, limit: int = 30,
         u: User = Depends(current_user), db: Session = Depends(get_db)):
    return catalog.get_menu(db, u, rid, query=query, max_price=max_price, min_spice=min_spice, max_spice=max_spice,
                            max_eta=max_eta, limit=min(limit, 30))


@router.get("/dishes/{did}")
def dish(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Dish, did)
    if not d:
        raise DomainError("DISH_NOT_FOUND", f"No dish {did}", 404)
    v = guardrails.check_dish(u.diet, u.allergens, d)
    dist = catalog.distance_km(catalog.default_address(db, u), d.restaurant)
    return {**catalog.dish_view(d, dist), "restaurant_id": d.restaurant_id, "safe_for_you": v.ok, "reason": v.reason}


@router.get("/cart")
def get_cart(u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = cart_svc.get_cart(db, u)
    out = cart_svc.summarize(db, u, c)
    db.commit()
    return out


@router.post("/cart/items")
def cart_add(body: CartAddIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart_svc.add_item(db, u, body.dish_id, body.quantity, body.set_quantity, body.budget, body.replace_cart)


@router.delete("/cart/items/{dish_id}")
def cart_remove(dish_id: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return cart_svc.add_item(db, u, dish_id, 0, True)


@router.post("/orders/preview")
def preview(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.preview(db, u)


@router.post("/orders", status_code=201)
def place(body: PlaceIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.place(db, u, body.confirmation_id, body.acknowledge_high_value)


@router.get("/orders")
def list_orders(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.list_orders(db, u, 30)


def _sse(uid: str, oid: str | None, request: Request, last_event_id: str | None, last: int | None):
    from ..services import live
    live.check_access(uid, oid)
    raw = last_event_id if last_event_id not in (None, "") else (str(last) if last is not None else None)
    try:
        after = max(0, int(raw)) if raw is not None else None
    except ValueError:
        after = None
    if live.OPEN_STREAMS[uid] >= live.MAX_STREAMS_PER_USER:
        raise DomainError("TOO_MANY_STREAMS", "Too many live connections; close another tab", 429)
    return StreamingResponse(live.event_stream(uid, oid, after, request.is_disconnected), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.get("/orders/events")
async def orders_events(request: Request, last_event_id: str | None = Header(None, alias="Last-Event-ID"),
                        last: int | None = Query(None, ge=0), u: User = Depends(current_user)):
    """Live updates for ALL of the user's active orders (SSE). Auth: normal Bearer header (use fetch, not EventSource)."""
    return _sse(u.id, None, request, last_event_id, last)


@router.get("/orders/{oid}/events")
async def order_events(oid: str, request: Request, last_event_id: str | None = Header(None, alias="Last-Event-ID"),
                       last: int | None = Query(None, ge=0), u: User = Depends(current_user)):
    """Live updates for one of the user's orders (SSE); 404 for anyone else's order."""
    return _sse(u.id, oid, request, last_event_id, last)


@router.get("/orders/{oid}")
def get_order(oid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.track(db, u, oid)


@router.post("/orders/{oid}/cancel")
def cancel(oid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return orders.cancel(db, u, oid)


@router.post("/internal/orders/{oid}/accept")
def internal_accept(oid: str, x_internal_token: str | None = Header(None), db: Session = Depends(get_db)):
    """Restaurant-acceptance event for the SIMULATED environment / authorised tests. Not user-callable:
    disabled (404) unless INTERNAL_API_TOKEN is configured, and requires that token in X-Internal-Token."""
    import secrets as _secrets
    tok = get_settings().internal_api_token
    if not tok:
        raise DomainError("NOT_FOUND", "Not found", 404)
    if not x_internal_token or not _secrets.compare_digest(x_internal_token.encode(), tok.encode()):
        raise DomainError("FORBIDDEN", "Invalid internal token", 403)
    return orders.accept(db, oid, source="internal-api")


# ---- Genie chat (SSE) ----
@router.post("/chat/stream")
async def chat_stream(body: ChatIn, authorization: str = Header(default=""), u: User = Depends(current_user)):
    from ..agent.runner import stream_chat
    token = authorization[7:].strip()
    uid = u.id

    async def gen():
        async for ev in stream_chat(uid, token, body.message, body.conversation_id):
            yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'], default=str)}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations")
def conversations(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Conversation).where(Conversation.user_id == u.id).order_by(Conversation.updated_at.desc()).limit(50))
    return [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat() + "Z"} for c in rows]


@router.get("/conversations/{cid}")
def conversation(cid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(Conversation, cid)
    if not c or c.user_id != u.id:
        raise DomainError("NOT_FOUND", "Conversation not found", 404)
    out = []
    for m in c.messages:
        if m.role == "user" and isinstance(m.content, str):
            out.append({"role": "user", "text": m.content, "trace": None})
        elif m.role == "assistant" and m.trace is not None:
            text = "".join(b.get("text", "") for b in m.content if b.get("type") == "text")
            out.append({"role": "assistant", "text": text, "trace": m.trace})
    return {"id": c.id, "title": c.title, "messages": out}


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(Conversation, cid)
    if c and c.user_id == u.id:
        db.delete(c)
        db.commit()


# ---- notifications (real order-status changes only) ----
def _advance_active(db: Session, u: User) -> None:
    """Make sure polling sees real progress even if the background simulator is off."""
    from sqlalchemy.exc import IntegrityError
    try:
        for o in db.scalars(select(orders.Order).where(orders.Order.user_id == u.id, orders.Order.status.in_(orders.ACTIVE))):
            orders.advance(db, o)
        db.commit()
    except IntegrityError:  # the simulator recorded the same transition first
        db.rollback()


@router.get("/notifications")
def get_notifications(limit: int = Query(30, ge=1, le=100), u: User = Depends(current_user), db: Session = Depends(get_db)):
    _advance_active(db, u)
    return notifications.list_for(db, u, limit)


@router.post("/notifications/read")
def read_notifications(body: NotifReadIn | None = None, u: User = Depends(current_user), db: Session = Depends(get_db)):
    b = body or NotifReadIn()
    return {"unread_count": notifications.mark_read(db, u, b.ids, b.order_id)}


# ---- favorites ----
@router.get("/favorites")
def get_favorites(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return favorites.list_for(db, u)


@router.put("/favorites/restaurants/{rid}")
def fav_restaurant(rid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return favorites.add(db, u, "restaurant", rid)


@router.delete("/favorites/restaurants/{rid}")
def unfav_restaurant(rid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return favorites.remove(db, u, "restaurant", rid)


@router.put("/favorites/dishes/{did}")
def fav_dish(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return favorites.add(db, u, "dish", did)


@router.delete("/favorites/dishes/{did}")
def unfav_dish(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return favorites.remove(db, u, "dish", did)


# ---- preference memory ----
@router.get("/preferences")
def get_preferences(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return preferences.view(db, u)


@router.put("/preferences")
def put_preferences(body: PreferencesIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    return preferences.set_explicit(db, u, body.likes, body.dislikes)


@router.delete("/preferences")
def reset_preferences(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return preferences.reset(db, u)


# ---- recommendations & alternatives ----
@router.get("/recommendations")
def get_recommendations(budget: int | None = Query(None, ge=1), u: User = Depends(current_user), db: Session = Depends(get_db)):
    return recommendations.recommend(db, u, budget)


@router.get("/alternatives")
def get_alternatives(dish_id: str, quantity: int = Query(1, ge=1, le=50), budget: int | None = Query(None, ge=1),
                     u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id)
    if not d:
        raise DomainError("DISH_NOT_FOUND", f"No dish {dish_id}", 404)
    return alternatives.explain(db, u, d, quantity, budget if budget is not None else u.default_budget)


# ---- voice (Deepgram, backend-mediated; the API key never reaches the browser) ----
@router.get("/voice/config")
def voice_config(u: User = Depends(current_user)):
    return voice.config()


@router.post("/voice/transcribe")
async def voice_transcribe(request: Request, language_: str | None = Query(None, alias="language"), u: User = Depends(current_user)):
    voice.rate_limit(u.id)
    pref = language_ if language_ in language.LANGUAGES else u.language
    audio = await request.body()
    return await voice.transcribe(audio, request.headers.get("content-type", ""), pref)


@router.post("/voice/speak")
async def voice_speak(body: SpeakIn, u: User = Depends(current_user)):
    voice.rate_limit(u.id)
    lang = body.language if body.language in ("en", "hi") else language.resolve(u.language, body.text)
    audio, ctype = await voice.speak(body.text, lang)
    return Response(content=audio, media_type=ctype, headers={"Cache-Control": "no-store"})
