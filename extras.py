"""GitHub accounts (add, switch, on/off), Heroku login guide, owner button and extra commands."""
from telegram import InlineKeyboardButton as Btn
from telegram.ext import ApplicationHandlerStop, CallbackQueryHandler, CommandHandler, MessageHandler, filters
import httpx

import config

B = None  # the running bot.py module


async def github_data(uid):
    doc = await B.store.get_user(uid) or {}
    return doc.get("github") or {"accounts": [], "active": None, "on": True}


async def save_github(uid, data):
    await B.store.db.users.update_one({"_id": uid}, {"$set": {"github": data}})


async def gh_token() -> str:
    """Active GitHub token of the current user. The server's GITHUB_TOKEN is only for bot owners."""
    data = await github_data(B._uid.get())
    if data["on"]:
        for a in data["accounts"]:
            if a["login"] == data["active"]:
                return B.store.fernet.decrypt(a["token"].encode()).decode()
        if B._uid.get() in config.OWNER_IDS:
            return config.GITHUB_TOKEN
    return ""


async def github_screen(update, ctx, edit=True):
    data = await github_data(update.effective_user.id)

    def build(ui):
        text = ui.t(":link: <b>GitHub</b>\n\nStatus: <b>" + ("ON" if data["on"] else "OFF") + "</b>\nActive account: <code>"
                    + B.esc(data["active"] or "none") + "</code>\n\n<blockquote>Public repos deploy without GitHub login. "
                    "Private repos need an account here and GitHub ON.</blockquote>")
        rows = [[ui.b("Add account", "x:ghadd", "new", "success"),
                 ui.b("Turn OFF" if data["on"] else "Turn ON", "x:ghtoggle", "cfg", "danger" if data["on"] else "success")]]
        for a in data["accounts"]:
            name = a["login"]
            rows.append([ui.b(("Using " if name == data["active"] else "Use ") + name, f"x:ghuse:{name}", "check", "primary"),
                         ui.b("Remove", f"x:ghdel:{name}", "del", "danger")])
        rows.append(B.back_row(ui))
        return text, rows

    await B.show(update, ctx, build, edit=edit)


async def guide_screen(update, ctx, edit=True):
    def build(ui):
        text = ui.t(
            ":key: <b>Heroku login, step by step</b>\n\n"
            "<b>Easy way (phone or PC)</b>\n"
            "1. Tap <b>Open Heroku</b> and log in\n"
            "2. Scroll to <b>API Key</b> and tap <b>Reveal</b>\n"
            "3. Copy the whole key\n"
            "4. Come back, tap <b>Paste my key</b> and send it\n\n"
            "<blockquote expandable><b>No API Key there, or it does not work?</b>\n"
            "Open <b>Authorizations</b> and create a new one, then copy the token that starts with HRKU-. "
            "Copy the <b>token</b>, not the ID.\nOn a computer you can also run <code>heroku authorizations:create</code></blockquote>\n"
            ":cfg: The key is stored encrypted and your message is deleted. Never post it in a group.")
        rows = [[Btn("Open Heroku", url="https://dashboard.heroku.com/account")],
                [Btn("Authorizations", url="https://dashboard.heroku.com/account/applications")],
                [ui.b("Paste my key", "link", "key", "success")], B.back_row(ui)]
        return text, rows

    await B.show(update, ctx, build, edit=edit)


async def on_button(update, ctx):
    q = update.callback_query
    uid = update.effective_user.id
    _, action, *rest = q.data.split(":", 2)
    await q.answer()
    ctx.user_data.pop("gh_wait", None)
    if action == "guide":
        return await guide_screen(update, ctx)
    if action == "ghadd":
        ctx.user_data["gh_wait"] = True
        return await B.show(update, ctx, B.txt(
            ":key: <b>Send your GitHub token</b>\n\nTap below, create a token with <code>repo</code> access, "
            "copy it and send it here. I will delete your message.",
            lambda ui: [[Btn("Create token", url="https://github.com/settings/tokens/new?scopes=repo&description=Heroku+Bot")],
                        [ui.b("Cancel", "x:gh", "fail", "danger")]]), edit=True)
    data = await github_data(uid)
    if action == "ghtoggle":
        data["on"] = not data["on"]
    elif action == "ghuse":
        data["active"], data["on"] = rest[0], True
    elif action == "ghdel":
        data["accounts"] = [a for a in data["accounts"] if a["login"] != rest[0]]
        if data["active"] == rest[0]:
            data["active"] = data["accounts"][0]["login"] if data["accounts"] else None
    if action != "gh":
        await save_github(uid, data)
    await github_screen(update, ctx)


async def add_token(update, ctx):
    msg = update.effective_message
    token = (msg.text or "").strip()
    try:
        await msg.delete()
    except Exception:
        pass
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get("https://api.github.com/user", headers={"Authorization": f"Bearer {token}", "User-Agent": "heroku-manager-bot"}) if token.isascii() else None
    if r is None or r.status_code != 200:
        return await B.say(update, ctx, ":fail: That token did not work. Send it again or use /cancel.")
    ctx.user_data.pop("gh_wait", None)
    uid, login = update.effective_user.id, r.json()["login"]
    data = await github_data(uid)
    data["accounts"] = [a for a in data["accounts"] if a["login"] != login][-4:]
    data["accounts"].append({"login": login, "token": B.store.fernet.encrypt(token.encode()).decode()})
    data["active"], data["on"] = login, True
    await save_github(uid, data)
    await github_screen(update, ctx, edit=False)


async def pending_text(update, ctx):
    if not ctx.user_data.get("gh_wait"):
        return
    await B.authed(add_token)(update, ctx)
    raise ApplicationHandlerStop


async def clear_pending(update, ctx):
    ctx.user_data.pop("gh_wait", None)


# command -> (description, app screen opener name)
APP_COMMANDS = {"app": "open_app", "restart": "open_app", "stop": "open_app", "startapp": "open_app", "delete": "open_app",
                "rename": "open_app", "deploy": "open_app", "dynos": "open_dynos", "config": "open_config",
                "releases": "open_releases", "addons": "open_addons", "domains": "open_domains", "stack": "open_stack"}
BUTTON_COMMANDS = {"account": ("acct", "Account"), "monitor": ("mon", "Auto-Restart"), "link": ("link", "Paste my key"),
                   "unlink": ("unlink", "Unlink")}


def app_command(opener):
    async def run(update, ctx):
        if not B._ws.get():
            return await guide_screen(update, ctx, edit=False)
        if not ctx.args:
            return await B.open_apps(update, ctx, edit=False)
        try:
            await getattr(B, opener)(update, ctx, ctx.args[0].lower(), edit=False)
        except B.HerokuError as err:
            await B.say(update, ctx, f":fail: <code>{B.esc(err)}</code>")
    return run


def button_command(data, label):
    async def run(update, ctx):
        await B.say(update, ctx, f":info: Tap to open <b>{label}</b>.", lambda ui: [[ui.b(label, data, "check", "primary")]])
    return run


def setup(app, module):
    global B
    B = module
    private = filters.ChatType.PRIVATE
    app.add_handler(MessageHandler(filters.COMMAND & private, clear_pending), group=-2)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & private, pending_text), group=-1)
    app.add_handler(CallbackQueryHandler(B.authed(on_button), pattern="^x:"))
    app.add_handler(CommandHandler("login", B.authed(lambda u, c: guide_screen(u, c, False)), filters=private))
    app.add_handler(CommandHandler("github", B.authed(lambda u, c: github_screen(u, c, False)), filters=private))
    for name, opener in APP_COMMANDS.items():
        app.add_handler(CommandHandler(name, B.authed(app_command(opener)), filters=private))
    for name, (data, label) in BUTTON_COMMANDS.items():
        app.add_handler(CommandHandler(name, B.authed(button_command(data, label)), filters=private))
