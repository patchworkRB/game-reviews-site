#!/usr/bin/env python3
"""Button Mashed: a dependency-free Python console game review site."""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import parse_qs, quote, unquote, urlparse


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
DB_PATH = Path(os.environ.get("BUTTON_MASHED_DB", DATA_DIR / "button_mashed.db"))
SECRET = os.environ.get("BUTTON_MASHED_SECRET", "dev-only-change-me-button-mashed").encode()
SESSION_DAYS = 30
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,24}$")

GAMES = [
    {
        "slug": "astro-bot",
        "title": "Astro Bot",
        "genre": "Platformer",
        "platforms": "PS5",
        "release_year": 2024,
        "blurb": "A joyful, inventive platforming tour that treats every level like a fresh toy box.",
        "image": "/static/images/astro-bot.png",
        "accent": "#63dcff",
    },
    {
        "slug": "elden-ring",
        "title": "Elden Ring",
        "genre": "Action RPG",
        "platforms": "PS5 · Xbox · PC",
        "release_year": 2022,
        "blurb": "A vast dark-fantasy adventure where curiosity, stubbornness, and a good dodge roll go a long way.",
        "image": "/static/images/elden-ring.png",
        "accent": "#d8b15d",
    },
    {
        "slug": "forza-horizon-5",
        "title": "Forza Horizon 5",
        "genre": "Racing",
        "platforms": "Xbox · PC · PS5",
        "release_year": 2021,
        "blurb": "A sun-soaked open-world celebration of fast cars, big jumps, and one-more-race energy.",
        "image": "/static/images/forza-horizon-5.png",
        "accent": "#ff7395",
    },
    {
        "slug": "zelda-tears-of-the-kingdom",
        "title": "Zelda: Tears of the Kingdom",
        "genre": "Adventure",
        "platforms": "Switch",
        "release_year": 2023,
        "blurb": "A sky-high sandbox built for improvised machines, strange solutions, and irresistible detours.",
        "image": "/static/images/zelda-totk.png",
        "accent": "#79e6be",
    },
    {
        "slug": "street-fighter-6",
        "title": "Street Fighter 6",
        "genre": "Fighting",
        "platforms": "PS5 · Xbox · PC",
        "release_year": 2023,
        "blurb": "An expressive, welcoming fighter with deep systems and enough swagger to fill an arena.",
        "image": "/static/images/street-fighter-6.png",
        "accent": "#ff795e",
    },
    {
        "slug": "baldurs-gate-3",
        "title": "Baldur's Gate 3",
        "genre": "RPG",
        "platforms": "PS5 · Xbox · PC",
        "release_year": 2023,
        "blurb": "A sprawling party-driven RPG where clever choices create stories worth retelling.",
        "image": "/static/images/baldurs-gate-3.png",
        "accent": "#b59aff",
    },
]

SEED_REVIEWS = [
    ("pixeljules", "astro-bot", 5, "Pure mechanical joy. Every stage introduces a trick, lets it sparkle, then moves on before the idea gets old."),
    ("dpad_dani", "astro-bot", 5, "The rare collectathon where I wanted every last secret. It feels generous from the first level to the credits."),
    ("nightquest", "elden-ring", 5, "I got lost, found something terrifying, and somehow walked away with my favorite gaming story of the year."),
    ("pixeljules", "elden-ring", 4, "The world is astonishing. A few late-game encounters wore me down, but the sense of discovery is unmatched."),
    ("turbo_mo", "forza-horizon-5", 4, "A perfect after-work game: pick a car, point it at the horizon, and make questionable decisions at 200 mph."),
    ("dpad_dani", "forza-horizon-5", 5, "Bright, fast, welcoming, and ridiculously polished. Even driving nowhere is fun."),
    ("nightquest", "zelda-tears-of-the-kingdom", 5, "My ridiculous bridge collapsed, rolled downhill, and still solved the puzzle. Ten out of ten engineering."),
    ("turbo_mo", "zelda-tears-of-the-kingdom", 4, "An astonishing playground, though the inventory juggling occasionally slows the magic down."),
    ("combo_casey", "street-fighter-6", 5, "Modern controls got me in the door; the depth kept me playing. The feedback on every hit is superb."),
    ("pixeljules", "street-fighter-6", 4, "Confident, colorful, and packed with ways to learn without feeling like homework."),
    ("combo_casey", "baldurs-gate-3", 5, "The game noticed my weird plan and rolled with it. Few RPGs make improvisation feel this rewarding."),
    ("nightquest", "baldurs-gate-3", 5, "A campaign-sized story generator with wonderful companions and consequences that actually stick."),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
    return "pbkdf2_sha256$260000$%s$%s" % (
        base64.urlsafe_b64encode(salt).decode(),
        base64.urlsafe_b64encode(digest).decode(),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, rounds, salt, expected = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.urlsafe_b64decode(salt), int(rounds)
        )
        return hmac.compare_digest(base64.urlsafe_b64encode(digest).decode(), expected)
    except (ValueError, TypeError):
        return False


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                genre TEXT NOT NULL,
                platforms TEXT NOT NULL,
                release_year INTEGER NOT NULL,
                blurb TEXT NOT NULL,
                image TEXT NOT NULL,
                accent TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                body TEXT NOT NULL CHECK (length(body) BETWEEN 30 AND 900),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, game_id)
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_token TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS reviews_game_idx ON reviews(game_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions(expires_at);
            """
        )
        for game in GAMES:
            connection.execute(
                """INSERT INTO games (slug, title, genre, platforms, release_year, blurb, image, accent)
                   VALUES (:slug, :title, :genre, :platforms, :release_year, :blurb, :image, :accent)
                   ON CONFLICT(slug) DO UPDATE SET title=excluded.title, genre=excluded.genre,
                     platforms=excluded.platforms, release_year=excluded.release_year,
                     blurb=excluded.blurb, image=excluded.image, accent=excluded.accent""",
                game,
            )
        # Seed accounts are display-only community voices; one shared unavailable
        # password hash keeps startup fast while leaving real accounts unaffected.
        seed_password_hash = hash_password(secrets.token_urlsafe(32))
        for username, slug, rating, body in SEED_REVIEWS:
            connection.execute(
                "INSERT OR IGNORE INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, seed_password_hash, utc_now()),
            )
            connection.execute(
                """INSERT OR IGNORE INTO reviews (user_id, game_id, rating, body, created_at, updated_at)
                   SELECT u.id, g.id, ?, ?, ?, ? FROM users u, games g
                   WHERE u.username = ? AND g.slug = ?""",
                (rating, body, utc_now(), utc_now(), username, slug),
            )


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def stars(rating: float, label: bool = True) -> str:
    rounded = round(rating)
    visual = "".join("<span class='star on'>★</span>" if i <= rounded else "<span class='star'>★</span>" for i in range(1, 6))
    aria = f" aria-label='{rating:.1f} out of 5 stars'" if label else " aria-hidden='true'"
    return f"<span class='stars' {aria}>{visual}</span>"


def signed_value(value: str) -> str:
    signature = hmac.new(SECRET, value.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(value.encode()).decode() + "." + signature


def unsign_value(value: str) -> str | None:
    try:
        payload, signature = value.rsplit(".", 1)
        decoded = base64.urlsafe_b64decode(payload).decode()
        expected = hmac.new(SECRET, decoded.encode(), hashlib.sha256).hexdigest()
        return decoded if hmac.compare_digest(signature, expected) else None
    except (ValueError, UnicodeDecodeError):
        return None


def game_card(game: sqlite3.Row, index: int = 0) -> str:
    rating = float(game["rating"] or 0)
    count = int(game["review_count"] or 0)
    return f"""
    <article class="game-card reveal" data-title="{esc(game['title'].lower())}" data-genre="{esc(game['genre'].lower())}" data-platform="{esc(game['platforms'].lower())}" style="--delay:{index * 65}ms; --accent:{esc(game['accent'])}">
      <a class="cover-link" href="/games/{quote(game['slug'])}" aria-label="Read reviews for {esc(game['title'])}">
        <img class="game-cover" src="{esc(game['image'])}" alt="Abstract illustrated cover for {esc(game['title'])}" loading="lazy">
        <span class="genre-stamp">{esc(game['genre'])}</span>
        <span class="card-arrow" aria-hidden="true">↗</span>
      </a>
      <div class="card-copy">
        <p class="platform-line">{esc(game['platforms'])}</p>
        <h3><a href="/games/{quote(game['slug'])}">{esc(game['title'])}</a></h3>
        <div class="rating-row">
          {stars(rating)}
          <strong>{rating:.1f}</strong>
          <span>({count} review{'s' if count != 1 else ''})</span>
        </div>
      </div>
    </article>
    """


def auth_controls(user: sqlite3.Row | None, csrf: str) -> str:
    if user:
        initial = esc(user["username"][0].upper())
        return f"""
        <div class="account-menu">
          <span class="avatar" aria-hidden="true">{initial}</span>
          <span class="account-name">{esc(user['username'])}</span>
          <form method="post" action="/logout">
            <input type="hidden" name="_csrf" value="{esc(csrf)}">
            <button class="text-button" type="submit">Log out</button>
          </form>
        </div>"""
    return """
      <button class="text-button" type="button" data-open-auth="login">Log in</button>
      <button class="button button-small" type="button" data-open-auth="signup">Join the club</button>
    """


def auth_dialogs(csrf: str, next_path: str = "/") -> str:
    return f"""
    <dialog class="auth-dialog" id="auth-dialog" aria-labelledby="auth-title">
      <button class="dialog-close" type="button" data-close-dialog aria-label="Close">×</button>
      <p class="eyebrow">PLAYER ONE, READY?</p>
      <h2 id="auth-title">Join Button Mashed</h2>
      <p class="dialog-intro">Save your takes, rate your backlog, and help other players find their next obsession.</p>
      <div class="auth-tabs" role="tablist" aria-label="Account options">
        <button class="auth-tab active" type="button" role="tab" aria-selected="true" data-auth-tab="signup">Create account</button>
        <button class="auth-tab" type="button" role="tab" aria-selected="false" data-auth-tab="login">Log in</button>
      </div>
      <form class="auth-form active" method="post" action="/signup" data-auth-panel="signup">
        <input type="hidden" name="_csrf" value="{esc(csrf)}">
        <input type="hidden" name="next" value="{esc(next_path)}">
        <label>Username <input name="username" autocomplete="username" minlength="3" maxlength="24" pattern="[A-Za-z0-9_-]+" required placeholder="pixel_player"></label>
        <label>Password <input name="password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required placeholder="8+ characters"></label>
        <button class="button button-wide" type="submit">Create my account <span aria-hidden="true">→</span></button>
        <p class="form-note">One username. No spam. Just good game talk.</p>
      </form>
      <form class="auth-form" method="post" action="/login" data-auth-panel="login" hidden>
        <input type="hidden" name="_csrf" value="{esc(csrf)}">
        <input type="hidden" name="next" value="{esc(next_path)}">
        <label>Username <input name="username" autocomplete="username" required placeholder="pixel_player"></label>
        <label>Password <input name="password" type="password" autocomplete="current-password" required placeholder="Your password"></label>
        <button class="button button-wide" type="submit">Back to the games <span aria-hidden="true">→</span></button>
      </form>
    </dialog>
    """


def shell(title: str, body: str, user: sqlite3.Row | None, csrf: str, flash: tuple[str, str] | None, next_path: str = "/") -> str:
    flash_html = ""
    if flash:
        message, kind = flash
        flash_html = f"<div class='toast toast-{esc(kind)}' role='status'><span>{esc(message)}</span><button type='button' aria-label='Dismiss'>×</button></div>"
    user_controls = auth_controls(user, csrf)
    dialogs = auth_dialogs(csrf, next_path)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#0b1020">
  <meta name="description" content="Button Mashed is a community for honest, five-star console game reviews.">
  <meta property="og:title" content="Button Mashed — Console game reviews by players">
  <meta property="og:description" content="Rate your backlog. Find your next obsession.">
  <meta property="og:image" content="/static/images/hero.png">
  <title>{esc(title)} · Button Mashed</title>
  <link rel="icon" href="/static/images/favicon.png" type="image/png">
  <link rel="stylesheet" href="/static/styles.css">
  <script src="/static/app.js" defer></script>
</head>
<body>
  <a class="skip-link" href="#main">Skip to content</a>
  <header class="site-header">
    <a class="wordmark" href="/" aria-label="Button Mashed home"><span class="wordmark-icon" aria-hidden="true">✦</span> BUTTON<br>MASHED</a>
    <button class="nav-toggle" type="button" aria-label="Toggle menu" aria-expanded="false">Menu</button>
    <nav class="main-nav" aria-label="Main navigation">
      <a href="/#games">Browse games</a>
      <a href="/#community">Community</a>
      <a href="/#how-it-works">How it works</a>
    </nav>
    <div class="header-actions">{user_controls}</div>
  </header>
  {flash_html}
  <main id="main">{body}</main>
  <footer class="site-footer">
    <div><a class="wordmark footer-mark" href="/"><span aria-hidden="true">✦</span> BUTTON MASHED</a><p>Good games. Honest takes. Zero backseat gaming.</p></div>
    <div class="footer-links"><a href="/#games">Browse</a><a href="/#community">Community</a><button type="button" data-open-auth="signup">Join the club</button></div>
    <p class="copyright">Built for players · © {datetime.now().year}</p>
  </footer>
  {dialogs}
</body>
</html>"""


def home_page(user: sqlite3.Row | None, csrf: str, flash: tuple[str, str] | None) -> str:
    with db() as connection:
        games = connection.execute(
            """SELECT g.*, ROUND(AVG(r.rating), 1) rating, COUNT(r.id) review_count
               FROM games g LEFT JOIN reviews r ON r.game_id = g.id
               GROUP BY g.id ORDER BY MAX(r.updated_at) DESC, g.title"""
        ).fetchall()
        total_reviews = connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
        total_players = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        latest = connection.execute(
            """SELECT r.rating, r.body, r.updated_at, u.username, g.title, g.slug
               FROM reviews r JOIN users u ON u.id=r.user_id JOIN games g ON g.id=r.game_id
               ORDER BY r.updated_at DESC LIMIT 3"""
        ).fetchall()

    cards = "".join(game_card(game, i) for i, game in enumerate(games))
    latest_reviews = "".join(
        f"""<article class="quote-card reveal">
          <div class="quote-top"><span class="mini-avatar">{esc(review['username'][0].upper())}</span><div><strong>@{esc(review['username'])}</strong><span>rated <a href="/games/{quote(review['slug'])}">{esc(review['title'])}</a></span></div>{stars(float(review['rating']))}</div>
          <blockquote>“{esc(review['body'])}”</blockquote>
        </article>"""
        for review in latest
    )
    body = f"""
    <section class="hero">
      <div class="hero-art" aria-hidden="true"><img src="/static/images/hero.png" alt=""></div>
      <div class="hero-copy reveal">
        <p class="eyebrow">THE CONSOLE GAME REVIEW CLUB</p>
        <h1>Your backlog<br>has <em>opinions.</em></h1>
        <p class="hero-deck">Log what you played, drop an honest five-star take, and find the games actually worth your weekend.</p>
        <div class="hero-actions">
          <a class="button" href="#games">Browse the board <span aria-hidden="true">↓</span></a>
          {"<a class='button button-ghost' href='#games'>Rate a game <span aria-hidden='true'>✦</span></a>" if user else "<button class='button button-ghost' type='button' data-open-auth='signup'>Start reviewing <span aria-hidden='true'>✦</span></button>"}
        </div>
      </div>
      <div class="hero-proof reveal">
        <div class="proof-avatars"><span>P</span><span>D</span><span>N</span><span>C</span></div>
        <p><strong>{total_reviews}+ honest takes</strong><br>from players, not press releases</p>
      </div>
      <span class="hero-sticker" aria-hidden="true">NO<br>SPOILERS<br>PLEASE</span>
    </section>

    <div class="ticker" aria-hidden="true"><div><span>PLAY IT</span><b>✦</b><span>RATE IT</span><b>✦</b><span>PASS IT ON</span><b>✦</b><span>PLAY IT</span><b>✦</b><span>RATE IT</span><b>✦</b><span>PASS IT ON</span><b>✦</b></div></div>

    <section class="games-section" id="games">
      <div class="section-heading reveal">
        <div><p class="eyebrow">FRESH OFF THE CONTROLLER</p><h2>What players<br>are rating now.</h2></div>
        <p>Six great places to start. Pick a cover, read the room, then add your own take.</p>
      </div>
      <div class="catalog-tools reveal">
        <label class="search-box"><span aria-hidden="true">⌕</span><span class="sr-only">Search games</span><input id="game-search" type="search" placeholder="Search titles, genres, platforms…" autocomplete="off"></label>
        <div class="filters" aria-label="Filter games"><button class="filter active" data-filter="all">All games</button><button class="filter" data-filter="ps5">PS5</button><button class="filter" data-filter="xbox">Xbox</button><button class="filter" data-filter="switch">Switch</button></div>
      </div>
      <div class="game-grid" id="game-grid">{cards}</div>
      <p class="empty-state" id="empty-state" hidden>No games match that search. Try another quest.</p>
    </section>

    <section class="community" id="community">
      <div class="community-copy reveal">
        <p class="eyebrow">THE GROUP CHAT, ORGANIZED</p>
        <h2>Real takes from people who actually hit start.</h2>
        <p>No numbered scores with three decimal places. Just a clear five-star rating and enough room to say what landed—or didn’t.</p>
        <dl><div><dt>{total_players}+</dt><dd>players</dd></div><div><dt>{total_reviews}+</dt><dd>reviews</dd></div><div><dt>0</dt><dd>paid takes</dd></div></dl>
      </div>
      <div class="quotes">{latest_reviews}</div>
    </section>

    <section class="how" id="how-it-works">
      <p class="eyebrow reveal">THREE BUTTON COMBO</p>
      <h2 class="reveal">Play. Rate. Repeat.</h2>
      <div class="steps">
        <article class="reveal"><span>01</span><div class="step-icon" aria-hidden="true">⌁</div><h3>Make your profile</h3><p>Claim a username and join the conversation in under a minute.</p></article>
        <article class="reveal"><span>02</span><div class="step-icon" aria-hidden="true">★★★★★</div><h3>Drop your rating</h3><p>Choose one to five stars and tell players what made the game click.</p></article>
        <article class="reveal"><span>03</span><div class="step-icon" aria-hidden="true">↗</div><h3>Find your next game</h3><p>Browse honest takes and spend less time scrolling the store.</p></article>
      </div>
    </section>

    <section class="final-cta reveal">
      <span class="cta-burst" aria-hidden="true">5/5<br>WOULD<br>JOIN</span>
      <p class="eyebrow">YOUR TURN, PLAYER</p>
      <h2>Got a game take<br>you can't keep in?</h2>
      <p>Good. That's exactly what we're here for.</p>
      {"<a class='button button-dark' href='#games'>Choose a game <span aria-hidden='true'>→</span></a>" if user else "<button class='button button-dark' type='button' data-open-auth='signup'>Join Button Mashed <span aria-hidden='true'>→</span></button>"}
    </section>
    """
    return shell("Console game reviews by players", body, user, csrf, flash)


def review_form(game: sqlite3.Row, user: sqlite3.Row | None, csrf: str, existing: sqlite3.Row | None) -> str:
    if not user:
        return f"""<div class="signin-card"><span aria-hidden="true">✦</span><h3>Played this one?</h3><p>Log in to add your five-star take and help another player decide.</p><button class="button" type="button" data-open-auth="login">Log in to review</button></div>"""
    selected = int(existing["rating"]) if existing else 0
    body = esc(existing["body"]) if existing else ""
    labels = ["Not for me", "Had moments", "Worth a play", "Great stuff", "All-timer"]
    inputs = "".join(
        f"<input type='radio' name='rating' value='{n}' id='rating-{n}' {'checked' if selected == n else ''} required><label for='rating-{n}' title='{labels[n-1]}'><span>★</span><span class='sr-only'>{n} star{'s' if n != 1 else ''}</span></label>"
        for n in range(5, 0, -1)
    )
    return f"""
    <form class="review-form" method="post" action="/review/{quote(game['slug'])}">
      <input type="hidden" name="_csrf" value="{esc(csrf)}">
      <div class="form-heading"><div><p class="eyebrow">YOUR TAKE</p><h3>{'Update your review' if existing else 'Rate this game'}</h3></div><span class="rating-hint" data-rating-hint>{labels[selected-1] if selected else 'Pick a rating'}</span></div>
      <fieldset class="star-input"><legend class="sr-only">Rating from one to five stars</legend>{inputs}</fieldset>
      <label class="review-label" for="review-body">What should other players know?</label>
      <textarea id="review-body" name="body" minlength="30" maxlength="900" required placeholder="What clicked? What didn't? Keep it spoiler-light…">{body}</textarea>
      <div class="form-bottom"><span><b data-character-count>{len(existing['body']) if existing else 0}</b>/900 characters</span><button class="button" type="submit">{'Update review' if existing else 'Post review'} <span aria-hidden="true">→</span></button></div>
    </form>"""


def game_page(slug: str, user: sqlite3.Row | None, csrf: str, flash: tuple[str, str] | None) -> str | None:
    with db() as connection:
        game = connection.execute(
            """SELECT g.*, ROUND(AVG(r.rating), 1) rating, COUNT(r.id) review_count
               FROM games g LEFT JOIN reviews r ON r.game_id=g.id WHERE g.slug=? GROUP BY g.id""",
            (slug,),
        ).fetchone()
        if not game:
            return None
        reviews = connection.execute(
            """SELECT r.*, u.username FROM reviews r JOIN users u ON u.id=r.user_id
               WHERE r.game_id=? ORDER BY r.updated_at DESC""",
            (game["id"],),
        ).fetchall()
        distribution = dict(
            connection.execute("SELECT rating, COUNT(*) count FROM reviews WHERE game_id=? GROUP BY rating", (game["id"],)).fetchall()
        )
        existing = None
        if user:
            existing = connection.execute("SELECT * FROM reviews WHERE game_id=? AND user_id=?", (game["id"], user["id"])).fetchone()

    rating = float(game["rating"] or 0)
    count = int(game["review_count"])
    bars = "".join(
        f"<div class='rating-bar'><span>{n}★</span><div><i style='width:{(distribution.get(n, 0) / count * 100) if count else 0:.0f}%'></i></div><b>{distribution.get(n, 0)}</b></div>"
        for n in range(5, 0, -1)
    )
    review_items = "".join(
        f"""<article class="review-item reveal">
          <div class="review-author"><span class="mini-avatar">{esc(review['username'][0].upper())}</span><div><strong>@{esc(review['username'])}</strong><time datetime="{esc(review['updated_at'])}">{datetime.fromisoformat(review['updated_at']).strftime('%b %d, %Y')}</time></div></div>
          <div>{stars(float(review['rating']))}<p>{esc(review['body'])}</p></div>
        </article>"""
        for review in reviews
    )
    body = f"""
    <section class="game-hero" style="--accent:{esc(game['accent'])}">
      <a class="back-link" href="/#games">← Back to the board</a>
      <div class="game-detail-grid">
        <div class="detail-cover reveal"><img src="{esc(game['image'])}" alt="Abstract illustrated cover for {esc(game['title'])}"><span class="cover-year">{game['release_year']}</span></div>
        <div class="detail-copy reveal">
          <p class="eyebrow">{esc(game['genre'])} · {esc(game['platforms'])}</p>
          <h1>{esc(game['title'])}</h1>
          <p class="detail-blurb">{esc(game['blurb'])}</p>
          <div class="big-rating"><strong>{rating:.1f}</strong><div>{stars(rating)}<span>Based on {count} player review{'s' if count != 1 else ''}</span></div></div>
          <div class="distribution">{bars}</div>
        </div>
      </div>
    </section>
    <section class="review-compose reveal">{review_form(game, user, csrf, existing)}</section>
    <section class="review-list">
      <div class="review-list-heading"><div><p class="eyebrow">PLAYER NOTES</p><h2>{count} honest take{'s' if count != 1 else ''}.</h2></div><p>Newest first · Spoiler-light by community agreement.</p></div>
      <div>{review_items or '<p class="empty-state">No reviews yet. Be the first player on the board.</p>'}</div>
    </section>
    """
    return shell(game["title"], body, user, csrf, flash, f"/games/{slug}")


class App(BaseHTTPRequestHandler):
    server_version = "ButtonMashed/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    @property
    def cookies(self) -> SimpleCookie:
        jar = SimpleCookie()
        jar.load(self.headers.get("Cookie", ""))
        return jar

    def cookie_value(self, name: str) -> str | None:
        morsel = self.cookies.get(name)
        return morsel.value if morsel else None

    def current_user(self) -> sqlite3.Row | None:
        token = self.cookie_value("bm_session")
        if not token:
            return None
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with db() as connection:
            row = connection.execute(
                """SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
                   WHERE s.token_hash=? AND s.expires_at > ?""",
                (token_hash, utc_now()),
            ).fetchone()
        return row

    def csrf(self) -> tuple[str, bool]:
        token = self.cookie_value("bm_csrf")
        if token and len(token) >= 32:
            return token, False
        return secrets.token_urlsafe(32), True

    def pop_flash(self) -> tuple[tuple[str, str] | None, bool]:
        raw = self.cookie_value("bm_flash")
        if not raw:
            return None, False
        decoded = unsign_value(raw)
        if not decoded:
            return None, True
        try:
            kind, message = json.loads(decoded)
            return (str(message), str(kind)), True
        except (ValueError, TypeError):
            return None, True

    def set_cookie_header(self, name: str, value: str, max_age: int | None = None, http_only: bool = False) -> str:
        parts = [f"{name}={value}", "Path=/", "SameSite=Lax"]
        if http_only:
            parts.append("HttpOnly")
        if self.headers.get("X-Forwarded-Proto") == "https":
            parts.append("Secure")
        if max_age is not None:
            parts.append(f"Max-Age={max_age}")
        return "; ".join(parts)

    def send_html(self, content: str, status: int = 200, cookies: list[str] | None = None) -> None:
        payload = content.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        for cookie in cookies or []:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(payload)

    def redirect(self, location: str, message: str | None = None, kind: str = "success", cookies: list[str] | None = None) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        headers = list(cookies or [])
        if message:
            headers.append(self.set_cookie_header("bm_flash", signed_value(json.dumps([kind, message])), 30, True))
        for cookie in headers:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def read_form(self) -> dict[str, str]:
        try:
            length = min(int(self.headers.get("Content-Length", 0)), 65_536)
        except ValueError:
            length = 0
        raw = self.rfile.read(length).decode("utf-8", "replace")
        return {key: values[0] for key, values in parse_qs(raw, keep_blank_values=True).items()}

    def valid_csrf(self, form: dict[str, str]) -> bool:
        cookie = self.cookie_value("bm_csrf") or ""
        return bool(cookie) and hmac.compare_digest(cookie, form.get("_csrf", ""))

    def safe_next(self, value: str | None) -> str:
        return value if value and value.startswith("/") and not value.startswith("//") else "/"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path.startswith("/static/"):
            self.serve_static(path)
            return
        if path == "/health":
            payload = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        user = self.current_user()
        csrf, set_csrf = self.csrf()
        flash, clear_flash = self.pop_flash()
        cookies = []
        if set_csrf:
            cookies.append(self.set_cookie_header("bm_csrf", csrf, 60 * 60 * 24 * 365))
        if clear_flash:
            cookies.append(self.set_cookie_header("bm_flash", "", 0, True))
        if path == "/":
            self.send_html(home_page(user, csrf, flash), cookies=cookies)
            return
        if path.startswith("/games/"):
            slug = path[len("/games/") :].strip("/")
            page = game_page(slug, user, csrf, flash)
            if page:
                self.send_html(page, cookies=cookies)
            else:
                self.send_html(not_found(user, csrf), 404, cookies)
            return
        self.send_html(not_found(user, csrf), 404, cookies)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        form = self.read_form()
        if not self.valid_csrf(form):
            self.redirect("/", "That form expired. Please try again.", "error")
            return
        if path == "/signup":
            self.signup(form)
        elif path == "/login":
            self.login(form)
        elif path == "/logout":
            self.logout()
        elif path.startswith("/review/"):
            self.save_review(path[len("/review/") :].strip("/"), form)
        else:
            self.send_error(404)

    def signup(self, form: dict[str, str]) -> None:
        username = form.get("username", "").strip()
        password = form.get("password", "")
        next_path = self.safe_next(form.get("next"))
        if not USERNAME_RE.fullmatch(username):
            self.redirect(next_path, "Use 3–24 letters, numbers, underscores, or dashes for your username.", "error")
            return
        if not 8 <= len(password) <= 128:
            self.redirect(next_path, "Your password needs at least 8 characters.", "error")
            return
        try:
            with db() as connection:
                cursor = connection.execute(
                    "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                    (username, hash_password(password), utc_now()),
                )
                user_id = cursor.lastrowid
        except sqlite3.IntegrityError:
            self.redirect(next_path, "That username is already on the board. Try another.", "error")
            return
        session_cookie = self.create_session(int(user_id))
        self.redirect(next_path, f"Welcome to the club, {username}!", cookies=[session_cookie])

    def login(self, form: dict[str, str]) -> None:
        username = form.get("username", "").strip()
        password = form.get("password", "")
        next_path = self.safe_next(form.get("next"))
        with db() as connection:
            user = connection.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone()
        if not user or not verify_password(password, user["password_hash"]):
            self.redirect(next_path, "That username and password combo didn't match.", "error")
            return
        session_cookie = self.create_session(int(user["id"]))
        self.redirect(next_path, f"Welcome back, {user['username']}!", cookies=[session_cookie])

    def create_session(self, user_id: int) -> str:
        raw = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        expiry = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        with db() as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (utc_now(),))
            connection.execute(
                "INSERT INTO sessions (token_hash, user_id, csrf_token, expires_at) VALUES (?, ?, ?, ?)",
                (token_hash, user_id, secrets.token_urlsafe(32), expiry),
            )
        return self.set_cookie_header("bm_session", raw, SESSION_DAYS * 86400, True)

    def logout(self) -> None:
        token = self.cookie_value("bm_session")
        if token:
            with db() as connection:
                connection.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
        self.redirect("/", "You're logged out. See you next session.", cookies=[self.set_cookie_header("bm_session", "", 0, True)])

    def save_review(self, slug: str, form: dict[str, str]) -> None:
        user = self.current_user()
        location = f"/games/{quote(slug)}"
        if not user:
            self.redirect(location, "Log in before posting a review.", "error")
            return
        try:
            rating = int(form.get("rating", "0"))
        except ValueError:
            rating = 0
        body = " ".join(form.get("body", "").split())
        if rating not in range(1, 6):
            self.redirect(location, "Pick a rating from one to five stars.", "error")
            return
        if not 30 <= len(body) <= 900:
            self.redirect(location, "Your review should be between 30 and 900 characters.", "error")
            return
        with db() as connection:
            game = connection.execute("SELECT id FROM games WHERE slug=?", (slug,)).fetchone()
            if not game:
                self.redirect("/", "We couldn't find that game.", "error")
                return
            now = utc_now()
            connection.execute(
                """INSERT INTO reviews (user_id, game_id, rating, body, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, game_id) DO UPDATE SET rating=excluded.rating,
                     body=excluded.body, updated_at=excluded.updated_at""",
                (user["id"], game["id"], rating, body, now, now),
            )
        self.redirect(location, "Your review is live. Nice take!")

    def serve_static(self, path: str) -> None:
        relative = path[len("/static/") :]
        target = (STATIC_DIR / relative).resolve()
        if not target.is_file() or STATIC_DIR.resolve() not in target.parents:
            self.send_error(404)
            return
        content = target.read_bytes()
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)


def not_found(user: sqlite3.Row | None, csrf: str) -> str:
    body = """<section class="not-found"><p class="eyebrow">404 · LOST LEVEL</p><h1>That screen is in another castle.</h1><p>Let's warp you back to the games people are actually playing.</p><a class="button" href="/">Return home →</a></section>"""
    return shell("Page not found", body, user, csrf, None)


def main() -> None:
    init_db()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), App)
    print(f"Button Mashed is live at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
