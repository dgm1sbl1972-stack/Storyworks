import re
from datetime import datetime, timedelta
from werkzeug.security import check_password_hash, generate_password_hash
from app.database import (
    query, query_one, execute, insert, update, to_int, now_str, reset_auto_increment,
    IntegrityErrors,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def slugify(text: str) -> str:
    """Convert text to URL-friendly slug."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text.strip("-")


def _like(term):
    """Case-insensitive 'contains' pattern with % and _ escaped (used with ESCAPE '!')."""
    t = term.strip().lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{t}%"


def _unique_slug(table, slug):
    base, n = slug, 1
    while query_one(f"SELECT id FROM {table} WHERE slug = ?", (slug,)):
        slug = f"{base}-{n}"
        n += 1
    return slug


def _get(table, row_id):
    rid = to_int(row_id)
    if rid is None:
        return None
    return query_one(f"SELECT * FROM {table} WHERE id = ?", (rid,))


def _delete(table, row_id):
    rid = to_int(row_id)
    if rid is not None:
        execute(f"DELETE FROM {table} WHERE id = ?", (rid,))


class User:
    @staticmethod
    def get_by_id(user_id):
        return _get("users", user_id)

    @staticmethod
    def get_by_username(username):
        u = (username or "").strip()
        return query_one("SELECT * FROM users WHERE username = ? OR email = ? ORDER BY id LIMIT 1", (u, u.lower()))

    @staticmethod
    def get_by_email(email):
        e = (email or "").strip().lower()
        return query_one("SELECT * FROM users WHERE email = ?", (e,))

    @staticmethod
    def create(username, email, password, role="client", full_name="", company="", phone=""):
        return insert("users", {
            "username": username.strip(),
            "email": email.strip().lower(),
            "password_hash": generate_password_hash(password),
            "role": role,
            "full_name": full_name.strip(),
            "company": company.strip(),
            "phone": phone.strip(),
            "created_at": now_str(),
            "last_login": None,
        })

    @staticmethod
    def update_client_profile(user_id, full_name, company, phone):
        update("users", to_int(user_id), {
            "full_name": full_name.strip(),
            "company": company.strip(),
            "phone": phone.strip(),
        })

    @staticmethod
    def verify_password(stored_hash, password):
        return check_password_hash(stored_hash, password)

    @staticmethod
    def update_password(user_id, new_password):
        update("users", to_int(user_id), {"password_hash": generate_password_hash(new_password)})

    @staticmethod
    def update_profile(user_id, username, email):
        update("users", to_int(user_id), {"username": username.strip(), "email": email.strip().lower()})

    @staticmethod
    def record_login(user_id):
        update("users", to_int(user_id), {"last_login": now_str()})


_CLIENT_COLS = """
    u.username AS client_username, u.full_name AS client_full_name, u.company AS client_company,
    u.phone AS client_phone, u.created_at AS client_created_at, u.last_login AS client_last_login
"""


def _clip(value, limit):
    """Trim a text value and cut it to the column size."""
    return str(value or "").strip()[:limit]


class Inquiry:
    @staticmethod
    def create(data):
        timeline = (data.get("timeline") or "").strip()
        msg = data.get("message", "") or ""
        if not timeline and "[Target Timeline:" in msg:
            m = re.search(r"\[Target Timeline:\s*([^\]]+)\]", msg)
            if m:
                timeline = m.group(1).strip()
        now = now_str()
        return insert("inquiries", {
            "user_id": to_int(data.get("user_id")),
            "first_name": (data.get("first_name") or "").strip(),
            "last_name": (data.get("last_name") or "").strip(),
            "email": (data.get("email") or "").strip(),
            "phone": (data.get("phone") or "").strip(),
            "company": (data.get("company") or "").strip(),
            "budget": (data.get("budget") or "").strip(),
            "timeline": timeline,
            "services": data.get("services", "") or "",
            "message": msg.strip(),
            "status": "new",
            "notes": "",
            "ip_address": data.get("ip_address", "") or "",
            # Task 7: where the lead came from
            "utm_source": _clip(data.get("utm_source"), 255),
            "utm_medium": _clip(data.get("utm_medium"), 255),
            "utm_campaign": _clip(data.get("utm_campaign"), 255),
            "utm_content": _clip(data.get("utm_content"), 255),
            "utm_term": _clip(data.get("utm_term"), 255),
            "fbclid": _clip(data.get("fbclid"), 500),
            "gclid": _clip(data.get("gclid"), 500),
            "page_url": _clip(data.get("page_url"), 1000),
            "referrer": _clip(data.get("referrer"), 1000),
            "event_id": _clip(data.get("event_id"), 100),
            "created_at": now,
            "updated_at": now,
        })

    @staticmethod
    def get_for_client(user_id, email=None):
        conds, params = [], []
        uid = to_int(user_id)
        if uid is not None:
            conds.append("user_id = ?")
            params.append(uid)
        if email and email.strip():
            conds.append("LOWER(email) = ?")
            params.append(email.strip().lower())
        if not conds:
            return []
        return query(f"SELECT * FROM inquiries WHERE {' OR '.join(conds)} ORDER BY id DESC", params)

    @staticmethod
    def get_client_stats(user_id, email=None):
        inquiries = Inquiry.get_for_client(user_id, email)
        return {
            "total": len(inquiries),
            "new": sum(1 for i in inquiries if i.get("status") == "new"),
            "in_progress": sum(1 for i in inquiries if i.get("status") in ("in_progress", "contacted")),
            "completed": sum(1 for i in inquiries if i.get("status") in ("closed", "completed")),
        }

    @staticmethod
    def get_all(status=None, search=None, date_from=None, date_to=None):
        where, params = [], []
        if status and status != "all":
            where.append("i.status = ?")
            params.append(status)
        if search and search.strip():
            pat = _like(search)
            cols = ["first_name", "last_name", "email", "company", "phone", "services"]
            where.append("(" + " OR ".join(f"LOWER(i.{c}) LIKE ? ESCAPE '!'" for c in cols) + ")")
            params.extend([pat] * len(cols))
        if date_from:
            where.append("i.created_at >= ?")
            params.append(str(date_from))
        if date_to:
            where.append("i.created_at <= ?")
            params.append(f"{date_to} 23:59:59")
        sql = f"SELECT i.*, {_CLIENT_COLS} FROM inquiries i LEFT JOIN users u ON u.id = i.user_id"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return query(sql + " ORDER BY i.id DESC", params)

    @staticmethod
    def get_by_id(inquiry_id):
        rid = to_int(inquiry_id)
        if rid is None:
            return None
        return query_one(f"SELECT i.*, {_CLIENT_COLS} FROM inquiries i LEFT JOIN users u ON u.id = i.user_id "
                         f"WHERE i.id = ?", (rid,))

    @staticmethod
    def update_status(inquiry_id, status):
        update("inquiries", to_int(inquiry_id), {"status": status, "updated_at": now_str()})

    @staticmethod
    def update_notes(inquiry_id, notes):
        update("inquiries", to_int(inquiry_id), {"notes": notes, "updated_at": now_str()})

    @staticmethod
    def delete(inquiry_id):
        _delete("inquiries", inquiry_id)

    @staticmethod
    def delete_all():
        execute("DELETE FROM inquiries")
        reset_auto_increment("inquiries")

    @staticmethod
    def get_stats():
        rows = query("SELECT status, COUNT(*) AS n FROM inquiries GROUP BY status")
        by = {r["status"]: int(r["n"]) for r in rows}
        return {
            "total": sum(by.values()),
            "new": by.get("new", 0),
            "contacted": by.get("contacted", 0),
            "in_progress": by.get("in_progress", 0),
            "closed": by.get("closed", 0),
            "not_interested": by.get("not_interested", 0),
        }


class Blog:
    @staticmethod
    def get_all(status=None):
        if status:
            return query("SELECT * FROM blogs WHERE status = ? ORDER BY id DESC", (status,))
        return query("SELECT * FROM blogs ORDER BY id DESC")

    @staticmethod
    def get_by_id(blog_id):
        return _get("blogs", blog_id)

    @staticmethod
    def get_by_slug(slug):
        return query_one("SELECT * FROM blogs WHERE slug = ?", (slug,))

    @staticmethod
    def create(data):
        slug = _unique_slug("blogs", data.get("slug") or slugify(data.get("title", "")))
        now = now_str()
        return insert("blogs", {
            "title": data.get("title"),
            "slug": slug,
            "category": data.get("category", "Blog"),
            "author": data.get("author", "Storyworks Studio"),
            "published_date": data.get("published_date") or datetime.now().strftime("%b %d, %Y"),
            "cover_image": data.get("cover_image", "") or "",
            "excerpt": data.get("excerpt", "") or "",
            "content": data.get("content", "") or "",
            "status": data.get("status", "published"),
            "views": 0,
            "created_at": now,
            "updated_at": now,
        })

    @staticmethod
    def update(blog_id, data):
        update("blogs", to_int(blog_id), {
            "title": data.get("title"),
            "slug": data.get("slug") or slugify(data.get("title", "")),
            "category": data.get("category", "Blog"),
            "author": data.get("author", "Storyworks Studio"),
            "published_date": data.get("published_date"),
            "cover_image": data.get("cover_image"),
            "excerpt": data.get("excerpt"),
            "content": data.get("content"),
            "status": data.get("status", "published"),
            "updated_at": now_str(),
        })

    @staticmethod
    def delete(blog_id):
        _delete("blogs", blog_id)

    @staticmethod
    def increment_views(blog_id):
        rid = to_int(blog_id)
        if rid is not None:
            execute("UPDATE blogs SET views = COALESCE(views, 0) + 1 WHERE id = ?", (rid,))


def _portfolio_images(data):
    thumbnail_image = (data.get("thumbnail_image") or data.get("cover_image") or "").strip()
    return {
        "cover_image": (data.get("cover_image") or thumbnail_image).strip(),
        "thumbnail_image": thumbnail_image,
        "banner_image": (data.get("banner_image") or "").strip(),
        "approach_image": (data.get("approach_image") or "").strip(),
        "approach": (data.get("approach") or "").strip(),
        "middle_banner_image": (data.get("middle_banner_image") or "").strip(),
    }


class Portfolio:
    @staticmethod
    def get_all(category=None, status=None):
        where, params = [], []
        if status:
            where.append("status = ?")
            params.append(status)
        if category and category != "all":
            where.append("category = ?")
            params.append(category)
        sql = "SELECT * FROM portfolio"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return query(sql + " ORDER BY id ASC", params)

    @staticmethod
    def get_by_id(item_id):
        return _get("portfolio", item_id)

    @staticmethod
    def get_by_slug(slug):
        return query_one("SELECT * FROM portfolio WHERE slug = ?", (slug,))

    @staticmethod
    def get_by_project_url(url):
        clean_url = url.split("?")[0].lstrip("/")
        return query_one("SELECT * FROM portfolio WHERE project_url = ? OR project_url = ? OR slug = ? "
                         "ORDER BY id LIMIT 1", (clean_url, "/" + clean_url, clean_url))

    @staticmethod
    def create(data):
        slug = _unique_slug("portfolio", data.get("slug") or slugify(data.get("title", "")))
        doc = {
            "title": data.get("title"),
            "slug": slug,
            "client": data.get("client", "") or "",
            "category": data.get("category", "") or "",
            "badge": data.get("badge", "") or "",
            **_portfolio_images(data),
            "gallery_images": data.get("gallery_images", "[]"),
            "short_desc": data.get("short_desc", "") or "",
            "full_desc": data.get("full_desc", "") or "",
            "quote": data.get("quote", "") or "",
            "year": data.get("year", "2026"),
            "project_url": data.get("project_url", "") or "",
            "is_featured": 1 if data.get("is_featured") else 0,
            "status": data.get("status", "published"),
            "created_at": now_str(),
        }
        return insert("portfolio", doc)

    @staticmethod
    def update(item_id, data):
        update("portfolio", to_int(item_id), {
            "title": data.get("title"),
            "slug": data.get("slug") or slugify(data.get("title", "")),
            "client": data.get("client"),
            "category": data.get("category"),
            "badge": data.get("badge"),
            **_portfolio_images(data),
            "gallery_images": data.get("gallery_images", "[]"),
            "short_desc": data.get("short_desc"),
            "full_desc": data.get("full_desc"),
            "quote": data.get("quote"),
            "year": data.get("year"),
            "project_url": data.get("project_url"),
            "is_featured": 1 if data.get("is_featured") else 0,
            "status": data.get("status", "published"),
        })

    @staticmethod
    def delete(item_id):
        _delete("portfolio", item_id)


class Service:
    @staticmethod
    def get_all(only_active=False):
        sql = "SELECT * FROM services"
        if only_active:
            sql += " WHERE is_active = 1"
        return query(sql + " ORDER BY display_order ASC, id ASC")

    @staticmethod
    def get_by_id(service_id):
        return _get("services", service_id)

    @staticmethod
    def create(data):
        return insert("services", {
            "title": data.get("title"),
            "slug": data.get("slug") or slugify(data.get("title", "")),
            "short_desc": data.get("short_desc", "") or "",
            "full_desc": data.get("full_desc", "") or "",
            "icon": data.get("icon", "") or "",
            "display_order": int(data.get("display_order", 0)),
            "is_active": 1 if data.get("is_active", 1) else 0,
            "created_at": now_str(),
        })

    @staticmethod
    def update(service_id, data):
        update("services", to_int(service_id), {
            "title": data.get("title"),
            "slug": data.get("slug") or slugify(data.get("title", "")),
            "short_desc": data.get("short_desc"),
            "full_desc": data.get("full_desc"),
            "icon": data.get("icon"),
            "display_order": int(data.get("display_order", 0)),
            "is_active": 1 if data.get("is_active", 1) else 0,
        })

    @staticmethod
    def delete(service_id):
        _delete("services", service_id)


class Setting:
    @staticmethod
    def get_all_dict():
        try:
            return {r["key"]: (r.get("value") or "") for r in query("SELECT `key`, value FROM settings")}
        except Exception:
            return {}

    @staticmethod
    def get(key, default=""):
        try:
            r = query_one("SELECT value FROM settings WHERE `key` = ?", (key,))
            return r.get("value", default) if r else default
        except Exception:
            return default

    @staticmethod
    def set(key, value, category="general"):
        if query_one("SELECT id FROM settings WHERE `key` = ?", (key,)):
            execute("UPDATE settings SET value = ?, category = ? WHERE `key` = ?", (value, category, key))
        else:
            insert("settings", {"key": key, "value": value, "category": category})


class Subscriber:
    @staticmethod
    def add(email):
        clean = (email or "").strip().lower()
        if not clean:
            return False
        try:
            if not query_one("SELECT id FROM subscribers WHERE email = ?", (clean,)):
                insert("subscribers", {"email": clean, "created_at": now_str()})
            return True
        except Exception:
            return False

    @staticmethod
    def get_all():
        return query("SELECT * FROM subscribers ORDER BY id DESC")

    @staticmethod
    def delete(sub_id):
        _delete("subscribers", sub_id)


class LoginHistory:
    """Admin-portal and client-portal logins are kept in separate tables,
    each with its own id sequence. `portal` is "admin" or "client"."""

    COLLECTIONS = {"admin": "admin_login_history", "client": "client_login_history"}

    @staticmethod
    def collection_name(portal):
        return LoginHistory.COLLECTIONS["admin" if portal == "admin" else "client"]

    @staticmethod
    def record_login(user, portal, ip_address="", user_agent=""):
        return insert(LoginHistory.collection_name(portal), {
            "user_id": to_int(user.get("id")),
            "username": user.get("username", ""),
            "role": user.get("role", ""),
            "login_at": now_str(),
            "logout_at": None,
            "ip_address": ip_address or "",
            "user_agent": user_agent or "",
        })

    @staticmethod
    def record_logout(entry_id, portal):
        update(LoginHistory.collection_name(portal), to_int(entry_id), {"logout_at": now_str()})

    @staticmethod
    def get_all(portal=None, limit=200):
        """Entries for one portal, or (portal=None) both tables merged newest first."""
        names = [LoginHistory.collection_name(portal)] if portal else list(LoginHistory.COLLECTIONS.values())
        rows = []
        for name in names:
            rows.extend(query(f"SELECT * FROM {name} ORDER BY login_at DESC, id DESC LIMIT {int(limit)}"))
        rows.sort(key=lambda d: d.get("login_at") or "", reverse=True)
        return rows[:limit]


_TS = "%Y-%m-%d %H:%M:%S"


class PasswordReset:
    """One pending OTP per user. The OTP itself is never stored, only its hash."""

    @staticmethod
    def create(user_id, otp, expiry_minutes):
        uid = to_int(user_id)
        now = datetime.now()
        execute("DELETE FROM password_resets WHERE user_id = ?", (uid,))
        insert("password_resets", {
            "user_id": uid,
            "otp_hash": generate_password_hash(otp),
            "attempts": 0,
            "sent_at": now.strftime(_TS),
            "expires_at": (now + timedelta(minutes=expiry_minutes)).strftime(_TS),
        })

    @staticmethod
    def _get(user_id):
        return query_one("SELECT * FROM password_resets WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                         (to_int(user_id),))

    @staticmethod
    def seconds_since_sent(user_id):
        doc = PasswordReset._get(user_id)
        return (datetime.now() - datetime.strptime(doc["sent_at"], _TS)).total_seconds() if doc else None

    @staticmethod
    def verify(user_id, otp, max_attempts):
        """Return "ok", "invalid", "expired" or "locked"."""
        doc = PasswordReset._get(user_id)
        if not doc:
            return "expired"
        if datetime.now() > datetime.strptime(doc["expires_at"], _TS):
            execute("DELETE FROM password_resets WHERE id = ?", (doc["id"],))
            return "expired"
        attempts = int(doc.get("attempts") or 0)
        if attempts >= max_attempts:
            return "locked"
        if not check_password_hash(doc["otp_hash"], otp):
            execute("UPDATE password_resets SET attempts = attempts + 1 WHERE id = ?", (doc["id"],))
            return "locked" if attempts + 1 >= max_attempts else "invalid"
        return "ok"

    @staticmethod
    def clear(user_id):
        execute("DELETE FROM password_resets WHERE user_id = ?", (to_int(user_id),))

class ApprovedEmail:
    """Emails the studio has approved for Client Portal registration.
    Only these emails can create a client account. Emails are stored lower-case,
    so the check ignores upper/lower case."""

    @staticmethod
    def normalize(email):
        return (email or "").strip().lower()

    @staticmethod
    def is_approved(email):
        e = ApprovedEmail.normalize(email)
        if not e:
            return False
        return query_one("SELECT id FROM approved_emails WHERE email = ?", (e,)) is not None

    @staticmethod
    def get_by_email(email):
        return query_one("SELECT * FROM approved_emails WHERE email = ?", (ApprovedEmail.normalize(email),))

    @staticmethod
    def get_all(search=None):
        """All approved emails, newest first, with the linked account (if one was created)."""
        sql = ("SELECT a.*, u.id AS account_id, u.username AS account_username, "
               "u.created_at AS account_created_at "
               "FROM approved_emails a LEFT JOIN users u ON u.email = a.email")
        params = []
        if search and search.strip():
            pat = _like(search)
            sql += (" WHERE LOWER(a.email) LIKE ? ESCAPE '!' OR LOWER(a.client_name) LIKE ? ESCAPE '!'"
                    " OR LOWER(a.company) LIKE ? ESCAPE '!'")
            params = [pat, pat, pat]
        return query(sql + " ORDER BY a.id DESC", params)

    @staticmethod
    def add(email, client_name="", company="", note="", approved_by=""):
        """Approve an email. Returns (ok, message)."""
        e = ApprovedEmail.normalize(email)
        if not e or not EMAIL_RE.match(e):
            return False, "Please enter a valid email address."
        if ApprovedEmail.get_by_email(e):
            return False, f"{e} is already approved for the Client Portal."
        try:
            insert("approved_emails", {
                "email": e,
                "client_name": (client_name or "").strip(),
                "company": (company or "").strip(),
                "note": (note or "").strip(),
                "approved_by": (approved_by or "").strip(),
                "created_at": now_str(),
            })
        except IntegrityErrors:
            return False, f"{e} is already approved for the Client Portal."
        return True, f"{e} approved. The client can now create their portal account with this email."

    @staticmethod
    def delete(entry_id):
        _delete("approved_emails", entry_id)

    @staticmethod
    def get_stats():
        rows = ApprovedEmail.get_all()
        registered = sum(1 for r in rows if r.get("account_id"))
        return {"total": len(rows), "registered": registered, "pending": len(rows) - registered}