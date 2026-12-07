"""Feedback receipts let a viewer choose which Guide exchanges to save."""
from datetime import datetime, timezone

from flask import current_app, jsonify
from itsdangerous import BadData, URLSafeSerializer
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from models import ChatFeedback, db
from utils.ai_provider import AIProvider, get_provider_name


REASONS = {
    "like": {"matched_taste", "good_recommendations", "clear_explanation", "accurate_details"},
    "dislike": {
        "missed_taste", "irrelevant_recommendations", "unclear_explanation",
        "inaccurate_details", "spoilers",
    },
}


def _serializer() -> URLSafeSerializer:
    return URLSafeSerializer(current_app.secret_key, salt="bingery-guide-feedback-v1")


def issue_feedback_token(user_id: int | None, prompt: str, reply: dict, provider: AIProvider | None, started=None) -> str:
    # A guest can rate this one reply by presenting its receipt. Account
    # receipts also require that user's JWT. Only rendered content goes into
    # the receipt, never the internal system prompt, tool calls or history.
    model = getattr(provider, "model", None)
    receipt = {
        "response_id": reply["response_id"],
        "user_id": user_id,
        "provider": get_provider_name() if provider is not None else "catalog",
        "model": model if isinstance(model, str) else None,
        "prompt": prompt,
        "response": reply["response"],
        "response_context": {
            key: reply[key] for key in ("suggested_anime", "suggested_actions", "seed_anime")
        },
    }
    if started is not None:
        from routes.contributions import collect_reply
        try:
            collect_reply(receipt, started)
        except SQLAlchemyError as exc:
            db.session.rollback()
            # SQL errors can include a private conversation in bound parameters.
            current_app.logger.warning("Guide contribution write failed (%s)", type(exc).__name__)
    return _serializer().dumps(receipt)


def update_feedback(data, user_id: int | None, *, remove: bool):
    if not isinstance(data, dict):
        return jsonify(error="Send feedback as a JSON object."), 400

    token = data.get("feedback_token")
    if not isinstance(token, str) or not token or not token.isascii():
        return jsonify(error="A valid reply is required."), 400
    try:
        receipt = _serializer().loads(token)
    except BadData:
        return jsonify(error="This feedback link is invalid."), 400
    if receipt["user_id"] != user_id:
        return jsonify(error="This reply belongs to a different viewer."), 403

    reply = ChatFeedback.response_id == receipt["response_id"]
    if remove:
        db.session.execute(delete(ChatFeedback).where(reply))
        db.session.commit()
        return "", 204

    rating = data.get("rating")
    if not isinstance(rating, str) or rating not in REASONS:
        return jsonify(error="Choose like or dislike."), 400
    reasons = data.get("reasons", [])
    if not isinstance(reasons, list) or any(
        not isinstance(reason, str) or reason not in REASONS[rating] for reason in reasons
    ):
        return jsonify(error="Choose reasons that match your rating."), 400
    comment = data.get("comment", "")
    if not isinstance(comment, str) or len(comment) > 2000:
        return jsonify(error="Write a comment of up to 2,000 characters."), 400

    feedback = {"rating": rating, "reasons": list(dict.fromkeys(reasons)), "comment": comment.strip()}
    now = datetime.now(timezone.utc)
    replace = update(ChatFeedback).where(reply).values(**feedback, updated_at=now)
    try:
        if db.session.execute(replace).rowcount == 0:
            db.session.add(ChatFeedback(**receipt, **feedback, created_at=now, updated_at=now))
        db.session.commit()
    except IntegrityError:
        # Another worker can insert the same receipt between update and
        # insert. Apply this complete set of fields to the winning row.
        db.session.rollback()
        if db.session.execute(replace).rowcount != 1:
            raise
        db.session.commit()
    return jsonify(feedback)
