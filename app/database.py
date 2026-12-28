"""
Database layer for Storyworks Studio.

- Production (GoDaddy cPanel): MySQL / MariaDB via PyMySQL, configured with
  MYSQL_HOST, MYSQL_DB, MYSQL_USER, MYSQL_PASSWORD (optional MYSQL_PORT).
- Local development / tests: if MYSQL_DB is not set, a SQLite file is used
  (SQLITE_PATH, default: <project>/storyworks_local.db). Data is kept between runs.

All SQL in models.py is written with "?" placeholders; they are converted to
"%s" automatically for MySQL.
"""
import os
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash
from app.config import Config

try:
    import pymysql
    import pymysql.cursors
except ImportError:  # only needed when MySQL is configured
    pymysql = None


def is_mysql():
    return Config.DATABASE_TYPE == "mysql"


# Exceptions raised on UNIQUE violations, for both engines
IntegrityErrors = (sqlite3.IntegrityError,) + ((pymysql.err.IntegrityError,) if pymysql else ())


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ─────────────────────────── connection helpers ───────────────────────────

def get_connection():
    """Open a new connection (one per operation keeps Passenger/gunicorn workers safe)."""
    if is_mysql():
        if pymysql is None:
            raise RuntimeError("PyMySQL is not installed. Add 'PyMySQL' to requirements.txt and run pip install.")
        try:
            return pymysql.connect(
                host=Config.MYSQL_HOST,
                port=Config.MYSQL_PORT,
                user=Config.MYSQL_USER,
                password=Config.MYSQL_PASSWORD,
                database=Config.MYSQL_DB,
                charset="utf8mb4",
                autocommit=True,
                connect_timeout=10,
                cursorclass=pymysql.cursors.DictCursor,
            )
        except Exception as e:
            raise RuntimeError(f"Could not connect to MySQL ({Config.MYSQL_USER}@{Config.MYSQL_HOST}/{Config.MYSQL_DB}): "
                               f"{type(e).__name__}: {e}") from e
    conn = sqlite3.connect(Config.SQLITE_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _sql(sql):
    return sql.replace("?", "%s") if is_mysql() else sql


def _row(r):
    if r is None:
        return None
    d = dict(r)
    if "id" in d and d["id"] is not None:
        d["_id"] = str(d["id"])  # kept for backward compatibility with old Mongo-based templates
    return d


def query(sql, params=()):
    """Run a SELECT and return a list of dicts."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(_sql(sql), tuple(params))
        return [_row(r) for r in cur.fetchall()]
    finally:
        conn.close()


def query_one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=()):
    """Run INSERT/UPDATE/DELETE. Returns lastrowid (for INSERTs)."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(_sql(sql), tuple(params))
        if not is_mysql():
            conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def insert(table, data):
    """Insert a dict into a table and return the new id."""
    cols = list(data.keys())
    col_sql = ", ".join(f"`{c}`" for c in cols)
    ph = ", ".join("?" for _ in cols)
    return execute(f"INSERT INTO {table} ({col_sql}) VALUES ({ph})", [data[c] for c in cols])


def update(table, row_id, data):
    """Update columns of one row by id."""
    if not data:
        return
    sets = ", ".join(f"`{c}` = ?" for c in data)
    execute(f"UPDATE {table} SET {sets} WHERE id = ?", list(data.values()) + [row_id])


def to_int(val):
    """IDs arrive as int or numeric string; anything else matches nothing."""
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    s = str(val).strip() if val is not None else ""
    return int(s) if s.isdigit() else None


def reset_auto_increment(table):
    if is_mysql():
        execute(f"ALTER TABLE {table} AUTO_INCREMENT = 1")
    else:
        try:
            execute("DELETE FROM sqlite_sequence WHERE name = ?", (table,))
        except sqlite3.OperationalError:
            pass


# ─────────────────────────── schema ───────────────────────────
# Written for MySQL; converted for SQLite in _ddl().
# Unique text columns use VARCHAR(191) so they fit utf8mb4 index limits on every MySQL/MariaDB version.

TABLES = {
    "users": """
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(191) NOT NULL UNIQUE,
            email VARCHAR(191) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL,
            role VARCHAR(20) DEFAULT 'client',
            full_name VARCHAR(255) DEFAULT '',
            company VARCHAR(255) DEFAULT '',
            phone VARCHAR(50) DEFAULT '',
            created_at VARCHAR(19),
            last_login VARCHAR(19) NULL
        )""",
    "inquiries": """
        CREATE TABLE IF NOT EXISTS inquiries (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NULL,
            first_name VARCHAR(255) DEFAULT '',
            last_name VARCHAR(255) DEFAULT '',
            email VARCHAR(255) DEFAULT '',
            phone VARCHAR(50) DEFAULT '',
            company VARCHAR(255) DEFAULT '',
            budget VARCHAR(100) DEFAULT '',
            timeline VARCHAR(255) DEFAULT '',
            services TEXT,
            message MEDIUMTEXT,
            status VARCHAR(30) DEFAULT 'new',
            notes TEXT,
            ip_address VARCHAR(255) DEFAULT '',
            utm_source VARCHAR(255) DEFAULT '',
            utm_medium VARCHAR(255) DEFAULT '',
            utm_campaign VARCHAR(255) DEFAULT '',
            utm_content VARCHAR(255) DEFAULT '',
            utm_term VARCHAR(255) DEFAULT '',
            fbclid VARCHAR(500) DEFAULT '',
            gclid VARCHAR(500) DEFAULT '',
            page_url VARCHAR(1000) DEFAULT '',
            referrer VARCHAR(1000) DEFAULT '',
            event_id VARCHAR(100) DEFAULT '',
            created_at VARCHAR(19),
            updated_at VARCHAR(19)
        )""",
    "blogs": """
        CREATE TABLE IF NOT EXISTS blogs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(500),
            slug VARCHAR(191) NOT NULL UNIQUE,
            category VARCHAR(255) DEFAULT 'Blog',
            author VARCHAR(255) DEFAULT 'Storyworks Studio',
            published_date VARCHAR(50),
            cover_image VARCHAR(500) DEFAULT '',
            excerpt TEXT,
            content MEDIUMTEXT,
            status VARCHAR(20) DEFAULT 'published',
            views INT DEFAULT 0,
            created_at VARCHAR(19),
            updated_at VARCHAR(19)
        )""",
    "portfolio": """
        CREATE TABLE IF NOT EXISTS portfolio (
            id INT AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(500),
            slug VARCHAR(191) NOT NULL UNIQUE,
            client VARCHAR(255) DEFAULT '',
            category VARCHAR(255) DEFAULT '',
            badge VARCHAR(255) DEFAULT '',
            cover_image VARCHAR(500) DEFAULT '',
            thumbnail_image VARCHAR(500) DEFAULT '',
            banner_image VARCHAR(500) DEFAULT '',
            approach_image VARCHAR(500) DEFAULT '',
            approach TEXT,
            middle_banner_image VARCHAR(500) DEFAULT '',
            gallery_images MEDIUMTEXT,
            short_desc TEXT,
            full_desc MEDIUMTEXT,
            quote TEXT,
            year VARCHAR(10),
            project_url VARCHAR(500) DEFAULT '',
            is_featured TINYINT DEFAULT 0,
            status VARCHAR(20) DEFAULT 'published',
            created_at VARCHAR(19)
        )""",
    "services": """
        CREATE TABLE IF NOT EXISTS services (
            id INT AUTO_INCREMENT PRIMARY KEY,
            title VARCHAR(255),
            slug VARCHAR(191) NOT NULL UNIQUE,
            short_desc TEXT,
            full_desc MEDIUMTEXT,
            icon VARCHAR(100) DEFAULT '',
            display_order INT DEFAULT 0,
            is_active TINYINT DEFAULT 1,
            created_at VARCHAR(19)
        )""",
    "settings": """
        CREATE TABLE IF NOT EXISTS settings (
            id INT AUTO_INCREMENT PRIMARY KEY,
            `key` VARCHAR(191) NOT NULL UNIQUE,
            value TEXT,
            category VARCHAR(50) DEFAULT 'general'
        )""",
    "subscribers": """
        CREATE TABLE IF NOT EXISTS subscribers (
            id INT AUTO_INCREMENT PRIMARY KEY,
            email VARCHAR(191) NOT NULL UNIQUE,
            created_at VARCHAR(19)
        )""",
    "admin_login_history": """
        CREATE TABLE IF NOT EXISTS admin_login_history (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NULL,
            username VARCHAR(255) DEFAULT '',
            role VARCHAR(20) DEFAULT '',
            login_at VARCHAR(19),
            logout_at VARCHAR(19) NULL,
            ip_address VARCHAR(255) DEFAULT '',
            user_agent TEXT
        )""",
    "client_login_history": """
        CREATE TABLE IF NOT EXISTS client_login_history (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NULL,
            username VARCHAR(255) DEFAULT '',
            role VARCHAR(20) DEFAULT '',
            login_at VARCHAR(19),
            logout_at VARCHAR(19) NULL,
            ip_address VARCHAR(255) DEFAULT '',
            user_agent TEXT
        )""",
    "password_resets": """
        CREATE TABLE IF NOT EXISTS password_resets (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            otp_hash VARCHAR(255) NOT NULL,
            attempts INT DEFAULT 0,
            sent_at VARCHAR(19),
            expires_at VARCHAR(19)
        )""",
    # Emails the admin has approved for Client Portal sign-up
    "approved_emails": """
        CREATE TABLE IF NOT EXISTS approved_emails (
            id INT AUTO_INCREMENT PRIMARY KEY,
            email VARCHAR(191) NOT NULL UNIQUE,
            client_name VARCHAR(255) DEFAULT '',
            company VARCHAR(255) DEFAULT '',
            note TEXT,
            approved_by VARCHAR(255) DEFAULT '',
            created_at VARCHAR(19)
        )""",
}


def _ddl(sql):
    if is_mysql():
        return sql.strip() + " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
    return sql.replace("INT AUTO_INCREMENT PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")


def create_tables():
    for sql in TABLES.values():
        execute(_ddl(sql))
    _add_missing_columns("inquiries", INQUIRY_ATTRIBUTION_COLUMNS)


# Task 7: lead attribution columns. Added to an existing inquiries table on startup if missing.
INQUIRY_ATTRIBUTION_COLUMNS = [
    ("utm_source", "VARCHAR(255) DEFAULT ''"),
    ("utm_medium", "VARCHAR(255) DEFAULT ''"),
    ("utm_campaign", "VARCHAR(255) DEFAULT ''"),
    ("utm_content", "VARCHAR(255) DEFAULT ''"),
    ("utm_term", "VARCHAR(255) DEFAULT ''"),
    ("fbclid", "VARCHAR(500) DEFAULT ''"),
    ("gclid", "VARCHAR(500) DEFAULT ''"),
    ("page_url", "VARCHAR(1000) DEFAULT ''"),
    ("referrer", "VARCHAR(1000) DEFAULT ''"),
    ("event_id", "VARCHAR(100) DEFAULT ''"),
]


def _existing_columns(table):
    if is_mysql():
        return {r["Field"] for r in query(f"SHOW COLUMNS FROM {table}")}
    return {r["name"] for r in query(f"PRAGMA table_info({table})")}


def _add_missing_columns(table, columns):
    have = _existing_columns(table)
    for name, definition in columns:
        if name not in have:
            try:
                execute(f"ALTER TABLE {table} ADD COLUMN `{name}` {definition}")
            except Exception:
                pass  # another worker added it at the same moment


def count(table):
    r = query_one(f"SELECT COUNT(*) AS n FROM {table}")
    return int(r["n"]) if r else 0


# ─────────────────────────── seed data ───────────────────────────

def _seed_portfolio():
    ts = now_str()
    items = [
        ("Shaanvi", "shaanvi", "Shaanvi", "Branding & Packaging", "SHAANVI", "assets/images/portfolio/hp/4.jpg",
         "/assets/portfolio_page/shaanvi posts/1_shaanvi.png", "/assets/portfolio_page/shaanvi posts/shaanvi-works.png",
         "We adopted an architectural minimalism philosophy focusing on light, form, and texture.",
         "/assets/portfolio_page/shaanvi posts/portfolio-works.png",
         "End-to-end brand identity, packaging design, and visual art direction for premium organic foods.",
         "Shaanvi approached Story Works Studio to create a timeless visual identity.",
         "We finally have a brand voice that feels as premium as our products. The level of intentionality in every design choice has given our team a clear North Star for all future growth.",
         "2026", "1_shaanvi.html"),
        ("Mantras", "mantras", "Mantras", "Brand Strategy & Identity", "MANTRAS", "assets/images/portfolio/hp/2.jpg",
         "/assets/portfolio_page/mantras/matras-banner.png", "/assets/portfolio_page/mantras/matra-works.png",
         "We built a clean and informative digital presence that balances clinical expertise with approachability.",
         "/assets/portfolio_page/mantras/phnbnr.png",
         "Holistic brand positioning and serene packaging for modern wellness lifestyle products.",
         "Holistic brand positioning and serene packaging for modern wellness lifestyle products.",
         "The transition from a concept to a living brand felt seamless under their guidance. They have a rare ability to bridge the gap between creative storytelling and real-world business logic.",
         "2026", "2_mantras.html"),
        ("Bhruhadrupi Hanuman Temple", "bhruhadrupi-temple", "Bhruhadrupi", "Architectural Visuals & Print", "BHRUHADRUPI",
         "assets/images/portfolio/hp/6.jpg", "/assets/portfolio_page/temple/portfolio-banners.png",
         "/assets/portfolio_page/temple/postfolio-about.png",
         "We crafted a spiritual and cultural preservation narrative that documents sacred temple architecture.",
         "/assets/portfolio_page/temple/portfolio-works.png",
         "Sacred architecture documentation, commemorative coffee table book, and cultural preservation.",
         "Sacred architecture documentation, commemorative coffee table book, and cultural preservation.",
         "Preserving sacred tradition while ensuring modern accessibility is a delicate balance. The studio handled our narrative with immense respect, creating a visual identity that is both timeless and resonant.",
         "2025", "6_temple.html"),
        ("Fishland", "fishland", "Fishland", "Retail & Environmental Branding", "FISHLAND", "assets/images/portfolio/hp/7.jpg",
         "/assets/portfolio_page/fishland/portfolio-banners.png", "/assets/portfolio_page/fishland/postfolio-about.png",
         "We positioned Fishland with bold, clean compositions and vibrant storytelling.",
         "/assets/portfolio_page/fishland/portfolio-works.png",
         "Coastal culinary branding, retail store graphics, and fresh seafood packaging.",
         "Coastal culinary branding, retail store graphics, and fresh seafood packaging.",
         "They helped us cut through a crowded market by finding our unique 'signal.' Our brand now speaks with a clarity and consistency that has significantly improved our customer trust and recall.",
         "2025", "5_fishland.html"),
        ("SBL Farms", "sbl-farms", "SBL-Farms", "Sustainable Agri-Branding", "SBL-FARMS", "assets/images/portfolio/hp/1.jpg",
         "/assets/portfolio_page/sbl_farm/portfolio-banners.png", "/assets/portfolio_page/sbl_farm/postfolio-about.png",
         "We articulated the heritage of our land and connected farm-to-table ethos with modern consumers.",
         "/assets/portfolio_page/sbl_farm/portfolio-works.png",
         "Organic farming branding, farm-gate packaging, and environmental storytelling.",
         "Organic farming branding, farm-gate packaging, and environmental storytelling.",
         "Story Works Studio didn't just design our packaging; they articulated the heritage of our land. They transformed our agricultural roots into a sophisticated brand that commands a premium market position.",
         "2025", "8_farms.html"),
        ("Achuthan Publications", "achuthan-publications", "Achuthan", "Editorial & Book Design", "ACHUTHAN PUBLICATIONS",
         "assets/images/portfolio/hp/9.jpg", "/assets/portfolio_page/books/portfolio-banners.png",
         "/assets/portfolio_page/books/postfolio-about.png",
         "We crafted an authoritative presence celebrating literature, typography and scholarship.",
         "/assets/portfolio_page/books/portfolio-works.png",
         "Fine typography, custom book covers, and artisanal print binding.",
         "Fine typography, custom book covers, and artisanal print binding.",
         "Working with Story Works Studio was an exercise in precision. They took decades of published history and distilled it into a cohesive, modern framework without losing our original soul.",
         "2025", "9_book.html"),
        ("SBL Foods", "sbl-foods", "SBL-Foods", "FMCG Brand Architecture", "SBL-FOODS", "assets/images/portfolio/hp/11.jpg",
         "/assets/portfolio_page/sbl_food/portfolio-banners.png", "/assets/portfolio_page/sbl_food/postfolio-about.png",
         "We helped position SBL Food as an emotion-led household brand celebrating purity and culinary heritage.",
         "/assets/portfolio_page/sbl_food/portfolio-works.png",
         "Multi-category FMCG packaging suite and corporate brand architecture.",
         "Multi-category FMCG packaging suite and corporate brand architecture.",
         "Story Works Studio didn't just design our packaging; they articulated the heritage of our land. They transformed our agricultural roots into a sophisticated brand that commands a premium market position.",
         "2026", "7_sblfood.html"),
        ("Bship", "bship", "Bship", "Corporate Digital Identity", "BSHIP", "assets/images/portfolio/hp/8.jpg",
         "/assets/portfolio_page/bship/bshipbnr.png", "/assets/portfolio_page/bship/postfolio-about.png",
         "We positioned BShip with clear structured communication reflecting logistics reliability.",
         "/assets/portfolio_page/bship/portfolio-works.png",
         "High-impact visual identity and interactive web experience for freight & maritime operations.",
         "High-impact visual identity and interactive web experience for freight & maritime operations.",
         "Launch strategy is where this studio truly shines. They orchestrated our market entry with surgical precision, ensuring our brand was not just seen, but immediately understood by our audience.",
         "2026", "4_bship.html"),
        ("PickleJar", "picklejar", "PickleJar", "Packaging & Art Direction", "PICKLEJAR", "assets/images/portfolio/hp/10.jpg",
         "/assets/portfolio_page/picklejar/portfolio-banners.png", "/assets/portfolio_page/picklejar/postfolio-about.png",
         "We built a warm visual identity bringing out the richness and nostalgia of homemade flavours.",
         "/assets/portfolio_page/picklejar/portfolio_bnr.png",
         "Nostalgic culinary roots reimagined with vibrant modern shelf appeal.",
         "Nostalgic culinary roots reimagined with vibrant modern shelf appeal.",
         "Launch strategy is where this studio truly shines. They orchestrated our market entry with surgical precision, ensuring our brand was not just seen, but immediately understood by our audience.",
         "2025", "3_picklejar.html"),
    ]
    for i, (title, slug, client, cat, badge, cover, banner, appr_img, approach, middle, short, full, quote, year, url) \
            in enumerate(items, start=1):
        insert("portfolio", {
            "id": i, "title": title, "slug": slug, "client": client, "category": cat, "badge": badge,
            "cover_image": cover, "thumbnail_image": cover, "banner_image": banner, "approach_image": appr_img,
            "approach": approach, "middle_banner_image": middle, "gallery_images": "[]",
            "short_desc": short, "full_desc": full, "quote": quote, "year": year, "project_url": url,
            "is_featured": 1, "status": "published", "created_at": ts,
        })


def _seed_services():
    ts = now_str()
    services = [
        ("Brand Strategy", "brand-strategy", "We move beyond aesthetics to architect the strategic soul of your business. By synthesizing market intelligence with intuition, we build the narrative frameworks that drive your brand’s future.", "fas fa-chart-line"),
        ("Brand Identity & Design", "brand-identity-design", "We craft visual legacies through intentional design, from signature logos to multi-sensory systems. Every touchpoint is engineered for flawless consistency, creating a timeless invitation into your brand’s world.", "fas fa-search"),
        ("Content & Copywriting", "content-copywriting", "Our narratives do more than fill space; they command attention and build lasting rapport. We translate complex value propositions into persuasive human stories that sell a philosophy, not just a product.", "fas fa-thumbs-up"),
        ("Digital Marketing", "digital-marketing", "Our approach integrates high-intent SEO and strategic social storytelling into performance-driven ecosystems that grow your community and your revenue in equal measure.", "fab fa-google"),
        ("Web & Experience Design", "web-experience-design", "We view the digital interface as a premier storefront. Our team designs high-conversion digital environments where elegant minimalism meets functional rigor, ensuring every click feels intuitive and every interaction reinforces trust.", "fas fa-laptop-code"),
        ("Launch & Campaign Strategy", "launch-campaign-strategy", "We transform entries into arrivals through strategic blueprints and high-impact storytelling. By orchestrating the pivotal moments where brands meet the world, we ensure your debut is both seen and felt.", "fas fa-code"),
    ]
    for i, (title, slug, desc, icon) in enumerate(services, start=1):
        insert("services", {"id": i, "title": title, "slug": slug, "short_desc": desc, "full_desc": desc,
                            "icon": icon, "display_order": i, "is_active": 1, "created_at": ts})


def _seed_blogs():
    ts = now_str()
    blogs = [
        ("Dominate the Namma Bengaluru Market: A Local SEO Guide for Local Businesses", "dominate-namma-bengaluru-market-local-seo", "Local SEO", "FEB 19, 2026", "/assets/blogs/a1.jpg",
         "If your business is not showing up when someone searches for your service in Bengaluru, you are losing customers in real time.",
         "If your business is not showing up when someone searches for your service in Bengaluru, you are losing customers in real time. Every day, potential buyers are searching for exactly what you offer."),
        ("Stop Buying Likes & Start Driving Sales: The ROI-First Social Media Strategy", "stop-buying-likes-start-driving-sales", "Performance Marketing", "FEB 25, 2026", "/assets/blogs/b1.jpg",
         "Most businesses put money into social media with the hope that being seen will lead to sales, but in reality, a lot of marketing spend goes to waste without an ROI-driven architecture.",
         "Most businesses put money into social media with the hope that being seen will lead to sales, but in reality, a lot of vanity metrics distract from what actually moves the needle."),
        ("Why Your Beautiful Website Is Losing Customers (And How to Fix It)", "why-your-website-is-losing-customers", "Web Design & CRO", "MAR 07, 2026", "/assets/blogs/c1.jpg",
         "A well-designed website can make a strong first impression, but design alone doesn't guarantee sales.",
         "A well-designed website can make a strong first impression, but design alone doesn't guarantee sales. Here is why pretty websites fail and how conversion architecture solves it."),
        ("In-House Marketing vs Hiring a Bangalore Agency: What’s the Real Cost?", "in-house-marketing-vs-hiring-agency-cost", "Strategy & Scaling", "MAR 16, 2026", "/assets/blogs/d1.jpg",
         "The choice between creating an internal marketing team and outsourcing to an external agency is frequently presented as a matter of comparing costs.",
         "The choice between creating an internal marketing team and outsourcing to an external agency is frequently presented as a matter of comparing costs. For a founder, though the true issue isn't how much you spend, it's the return you receive for it."),
        ("The 2026 Digital Marketing Playbook for Bangalore SMEs: What Actually Works", "digital-marketing-playbook-bangalore-smes", "Digital Growth", "MAR 20, 2026", "/assets/blogs/e1.jpg",
         "Digital marketing has advanced to the stage where fragmented initiatives no longer yield significant outcomes.",
         "Digital marketing has advanced to the stage where fragmented initiatives no longer yield significant outcomes. For small and medium-sized enterprises in Bengaluru, the issue is not an absence of avenues but rather clarity on what truly fuels expansion."),
        ("Why Most Businesses Struggle With Marketing Even After Spending on It", "why-businesses-struggle-with-marketing", "Marketing Strategy", "MAR 26, 2026", "/assets/blogs/f1.jpg",
         "Building a brand today comes with far more challenges than just creating a product and putting it online.",
         "Building a brand today comes with far more challenges than just creating a product and putting it online. The absence of a suitable marketing framework is one of the most serious difficulties companies confront."),
    ]
    for i, (title, slug, cat, date, cover, excerpt, content) in enumerate(blogs, start=1):
        insert("blogs", {"id": i, "title": title, "slug": slug, "category": cat, "author": "Storyworks Studio",
                         "published_date": date, "cover_image": cover, "excerpt": excerpt, "content": content,
                         "status": "published", "views": 0, "created_at": ts, "updated_at": ts})


DEFAULT_SETTINGS = [
    ("site_name", "Storyworks Studio", "general"),
    ("site_tagline", "Where Strategy Meets Storytelling", "general"),
    ("contact_email", "hello@storyworks.studio", "contact"),
    ("contact_phone", "+91 98765 43210", "contact"),
    ("contact_address", "Bengaluru, Karnataka, India", "contact"),
    ("instagram_url", "https://www.instagram.com/storyworks.studio?igsi=aG5jY2w3YjA0amRy&utm_source=qr", "social"),
    ("linkedin_url", "https://linkedin.com", "social"),
    ("twitter_url", "https://x.com", "social"),
]


def _insert_default_admin():
    insert("users", {
        "username": Config.DEFAULT_ADMIN_USERNAME,
        "email": Config.DEFAULT_ADMIN_EMAIL.strip().lower(),
        "password_hash": generate_password_hash(Config.DEFAULT_ADMIN_PASSWORD),
        "role": "admin",
        "full_name": "Studio Admin",
        "company": "Storyworks Studio",
        "phone": "+91 73492 51972",
        "created_at": now_str(),
        "last_login": None,
    })


def init_db(app=None, run_seed=True):
    """Create tables (if missing) and insert default data on an empty database."""
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    if is_mysql():
        print(f"[*] Connecting to MySQL ({Config.MYSQL_USER}@{Config.MYSQL_HOST}/{Config.MYSQL_DB})...")
    else:
        print(f"[!] MYSQL_DB not set - using local SQLite file: {Config.SQLITE_PATH}")

    create_tables()
    print(f"[*] Connected to {Config.DATABASE_TYPE} - tables ready.")

    if not run_seed:
        return

    if count("users") == 0:
        try:
            _insert_default_admin()
            print(f"[*] Created default admin user: {Config.DEFAULT_ADMIN_USERNAME}")
        except IntegrityErrors:
            pass  # another worker created it at the same moment

    for key, value, category in DEFAULT_SETTINGS:
        if not query_one("SELECT id FROM settings WHERE `key` = ?", (key,)):
            try:
                insert("settings", {"key": key, "value": value, "category": category})
            except IntegrityErrors:
                pass  # another worker inserted it at the same moment

    for table, seed in (("portfolio", _seed_portfolio), ("services", _seed_services), ("blogs", _seed_blogs)):
        if count(table) == 0:
            try:
                seed()
            except IntegrityErrors:
                pass  # another worker seeded it at the same moment

    print(f"[*] {Config.DATABASE_TYPE} database initialized successfully.")