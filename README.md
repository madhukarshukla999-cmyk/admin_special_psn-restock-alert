# PSN Gift Card Stock Bot

Checks PlayStation Store gift cards (every value) on several Indian stores every ~3 minutes. When a card comes back in stock, it sends a Telegram message with the value, the price and a buy link.

| Store | How it's checked | Status |
|---|---|---|
| GyFTR | Brand page data (`gyftr.com/sony-playstation`) | ✅ Works |
| GamesTheShop | Store's own search API | ✅ Works |
| DigiStore | WooCommerce Store API (`playstation-card` category) | ✅ Works |
| Flipkart | Search results: a card tile without "Coming Soon" / "Currently unavailable" is in stock | ✅ Works |
| Rooter | Product page data, per-value outOfStock flags, every 60 s | ✅ Works |
| Hubble | Gaming category list; PlayStation appears only when in stock, every 60 s | ✅ Works |
| JioGames Store | PlayStation collection (cards are hidden when sold out), every 60 s | ✅ Works |
| Amazon.in | Listings from `config.yaml`, checked via the mobile product page (the ₹4000 card every 60 s) | ✅ Works |
| Blinkit | Product API with your location (pincode 271001 → lat/lon) | ⚠️ Off by default; test with `--test-blinkit` (blocks cloud IPs) |
| Small shops: GamePrex, Simply Gaming, Hitech Gamez, Games Kart, E2Z Store, NI Store, Sheenu Game Center, HG World, Stan Shop, KRG Kart, E Mart, Venus Games | Shop's own Shopify or WooCommerce product API (platform found automatically), every 120 s | 🧪 New; check with `--list` |
| Paytm, CRED | — | ❌ Not included (see below) |

## How alerts work
- **First start:** one summary message listing what's in stock right now.
- **After that:** a message only when a card goes from out of stock to in stock, or a new in-stock listing appears.
- **Store problems:** if a store fails 5 checks in a row, you get one ⚠️ warning, and a ✅ message when it recovers. A failed check never counts as "out of stock", so you won't get false restock alerts.

## Setup

### 1. Telegram
1. In Telegram, message **@BotFather**, send `/newbot` and copy the token.
2. Send any message to your new bot. Then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the number under `"chat":{"id": ...}`.
3. Run `cp .env.example .env` and fill in both values.

### 2. Google Cloud VM
Create a small VM. An **e2-micro** running Debian 12 or Ubuntu is enough, and it's in the free tier in `us-central1`, `us-west1` and `us-east1`. Then:

```bash
gcloud compute ssh <vm-name>
git clone <this repo> psn-stock-bot && cd psn-stock-bot
cp .env.example .env && nano .env              # paste token + chat id
sudo bash deploy/install.sh                     # installs + starts a systemd service
sudo journalctl -u psn-bot -f                   # watch the logs
```
The service starts on boot and restarts if it crashes.

### Oracle Cloud (Always Free)
The bot only makes outgoing connections, so there are no ports to open and no web server to set up.

1. **Create the VM:** in the Oracle Cloud console go to **Compute → Instances → Create instance**.
   - **Image:** *Canonical Ubuntu 24.04* (it ships Python 3.12, the version this bot uses).
   - **Shape:** *VM.Standard.A1.Flex* (Ampere, ARM) with 1 OCPU and 6 GB RAM, or *VM.Standard.E2.1.Micro* (AMD, 1 GB RAM). Both are marked *Always Free-eligible*. If A1 says *Out of capacity*, try another availability domain, try again later, or use E2.1.Micro.
   - **Networking:** keep the default VCN and *Assign a public IPv4 address*.
   - **SSH keys:** *Generate a key pair for me* and download the private key (or paste your own public key).
2. **Log in and install:**
   ```bash
   chmod 600 ~/Downloads/ssh-key-*.key
   ssh -i ~/Downloads/ssh-key-*.key ubuntu@<public-ip>
   sudo apt-get update && sudo apt-get install -y git
   git clone https://github.com/madhukarshukla999-cmyk/psn-stock-bot.git && cd psn-stock-bot
   cp .env.example .env && nano .env              # paste token + chat id
   sudo bash deploy/install.sh                     # installs + starts the psn-bot service
   sudo journalctl -u psn-bot -f                   # watch the logs
   ```
   The live copy and its `.env` are in `/opt/psn-stock-bot`. To change settings later: `sudo nano /opt/psn-stock-bot/.env` (or `config.yaml`), then `sudo systemctl restart psn-bot`.

   **Updates:** the bot updates `/opt/psn-stock-bot` itself (`/update` in Telegram, or automatically every `auto_update_hours`). You don't need to SSH in. Only re-run `install.sh` after a fresh `git pull` in your clone, because it copies the clone over `/opt/psn-stock-bot`: an older clone would put old code back.
   Installed before self-update was added? Run once: `cd ~/psn-stock-bot && git pull && sudo bash deploy/install.sh`.
3. **Blinkit and GyFTR:** both block cloud IPs, and Oracle's IPs count as cloud. Check from the VM:
   ```bash
   cd /opt/psn-stock-bot && sudo -u psnbot .venv/bin/python -m psnbot --test-blinkit
   ```
   If it's blocked, add `BLINKIT_WARP=1` to `/opt/psn-stock-bot/.env` and restart. The WARP tunnel works on both the ARM (A1) and AMD shapes.
4. **Stop other copies:** only one copy may run per Telegram bot, so turn off the Heroku worker dyno or the PC task. You can copy your data across first with `--export-state` / `--import-state`, or copy `data/state.json` into `/opt/psn-stock-bot/data/` (then `sudo chown psnbot:psnbot` it).
5. **Idle instances:** Oracle can stop Always Free VMs that look idle over 7 days (CPU, network and, on A1, memory all below about 20%). This bot uses very little, so it can trigger this. Upgrading the account to **Pay As You Go** removes the rule, and Always Free resources stay free. Set a small budget alert under **Billing → Budgets** so you notice if anything starts to cost money.

### Windows PC (start automatically at login)
From the `psn-stock-bot` folder, after creating `.venv`, installing requirements and filling in `.env`:
```
powershell -ExecutionPolicy Bypass -File deploy\windows\install-autostart.ps1
```
This creates a Task Scheduler task called **PSN Stock Bot**. It runs hidden at login, restarts if it crashes and keeps running on battery. Logs go to `data\bot.log`.
- Stop: `schtasks /End /TN "PSN Stock Bot"` · Start: `schtasks /Run /TN "PSN Stock Bot"`
- Remove: `powershell -ExecutionPolicy Bypass -File deploy\windows\uninstall-autostart.ps1`
- Set Windows Sleep to **Never**, or the checks stop while the PC sleeps.
- Only one copy can run at a time (`data\bot.lock`), so stop the task before running `python -m psnbot` by hand.

### Heroku (worker dyno + Postgres)
Heroku wipes the disk on every restart, so the bot saves everything (stock, history, people, settings) to **Heroku Postgres** whenever `DATABASE_URL` is set. On a PC it keeps using `data/state.json`.
1. Create an app, then **Resources → Add-ons → Heroku Postgres (Essential-0)**. This sets `DATABASE_URL`.
2. **Settings → Config Vars:** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and optionally the `SMTP_*` settings. **Blinkit** blocks cloud IPs, so set **`BLINKIT_WARP=1`**. This routes Blinkit and GyFTR (both block Heroku) through a free Cloudflare WARP tunnel. Use `WARP_STORES=blinkit,gyftr,amazon` to choose which stores use it. (Alternatively, `BLINKIT_PROXY=http://user:pass@host:port` for your own proxy.) Check with **More → Run console** → `python -m psnbot --test-blinkit`.
3. **Deploy → GitHub:** connect this repo, enable **Automatic deploys** from `main`, then click **Deploy Branch**.
4. **Resources:** turn the **worker** dyno on (the `Procfile` has no web process).
5. Optional: copy your PC's data into the database. Stop the PC bot, then run on the PC: `set DATABASE_URL=<value from Config Vars>` and `.venv\Scripts\python -m psnbot --import-state data\state.json`.

Only run **one** copy per Telegram bot, so stop the PC task (`uninstall-autostart.ps1`). Auto-update is off on Heroku, since automatic deploys update it. Logs: **More → View logs**.

### Laptop browser extension (fast checkout)
The `extension/` folder is a Chrome/Edge extension. When the bot finds a restock, it opens the card on your laptop **within about a second** and goes to checkout. **You always pay yourself**: it never places an order, and stops at the payment/OTP step.
- **GamesTheShop:** opens the card, clicks **BUY NOW**, then **Pay Now**, so Paytm's QR is on screen to scan with your phone. Or set your UPI ID in the options and it sends the request to your UPI app instead; you only enter your PIN.
- **Amazon:** opens the product page and clicks **Buy Now**. At checkout it picks **Scan and Pay with UPI**, clicks **Use this payment method**, then **Pay with UPI**, and highlights the QR. You scan it and enter your PIN. If there is no Buy Now button, it uses Add to Cart, then Proceed to Buy. You can turn off the UPI steps in Options.
- **GamesTheShop auto-buy from the server (no PC needed):** send `/buy` (or tap 🛒 in `/panel`) and use the buttons: **➕ Add account** (type the mobile number, then the OTP from the SMS), **🌐 Add from browser** (for accounts that log in with **Google / Gmail**: log in on gamestheshop.com in Chrome, then paste the one-time code from Telegram into the extension's Options → *Send GamesTheShop login to the bot*; the login is sent encrypted with that code and works once, within 10 minutes), **🟢 Turn auto-buy ON**, **🧪 Test with a link**, **🗑 Remove**. When GamesTheShop cards restock, every logged-in account places **one order per card** (highest value first) through GamesTheShop's own API, and each order's Paytm UPI QR is sent to your DM. QRs are deleted after 5 minutes. Each QR has **❌ Cancel** (removes it now; the unpaid order expires by itself) and, with a UPI ID saved (**✏️ UPI ID** in `/buy`), **📲 Send to my UPI ID** (a payment request to your UPI app). **💳 Pay by: 📲 UPI request** sends that request automatically for every order, with the QR as a backup. The same account doesn't order the same card again within 10 minutes. Nothing is paid until you scan a QR. **After a payment** the bot reads the order back from GamesTheShop and tells you whether the shop recorded it (✅), whether it failed (❌), or whether the money didn't reach the order (⌛ – send the shown details and your UPI reference to their support). **🔄 I paid – check now** under any payment re-checks on demand (and deletes the QR once it's paid). **Screenshots (optional):** with `GTS_SCREENSHOT=1` in `.env` (then `sudo bash deploy/install.sh`), the server opens GamesTheShop in a headless Chromium logged in as that account and sends a 📸 screenshot of the order after the ✅/❌ message, also when you tap 🔄. It needs ~150–300 MB RAM while it runs, so add swap on a 1 GB VM. If the order page isn't found automatically, set `gts_orders_url` in `config.yaml` to the address of the site's orders page. The test places real orders now to check it works.
- **Card values:** `only_values` in `config.yaml` (default `[1000, 2000, 3000, 4000, 5000]`) limits the bot to those values on every store, and Options → *Card values* does the same in the extension. Other values aren't checked or alerted; a card whose value can't be read from its title is kept.
- **Amazon with Amazon Pay balance (optional, buys by itself):** Options → *💰 Amazon: buy automatically with Amazon Pay balance*. On the payment page the extension ticks **Use your ₹… Amazon Pay Balance**, and on the review page presses **Place your order** — only if the balance pays the **whole** order, the order total isn't more than the card's value (so never quantity 2 or another item), and it's within your **per-order** and **per-day** limits (₹5000 each by default). Anything else: it stops and tells you; a balance that's too low falls back to the UPI QR. `/extension test` never presses Place your order. Every order is reported as **✅ PURCHASE COMPLETE** with a screenshot (needs *Allow screenshots*). Off by default.
- **Amazon e-gift cards** (listings that ask for an amount and a recipient email, e.g. "PlayStation E-Gift Card"): set **Amazon e-gift card email** in Options. The extension picks the **highest amount** among your card values, fills in that email (and the "From" name if empty), then continues to checkout as usual. Without the email set it stops and tells you in the log.
- **GamesTheShop checked from your own browser (optional):** Options → *👀 Check GamesTheShop from this browser*. Every second by default (1 s minimum), the extension asks GamesTheShop's stock API for all PlayStation cards from your home internet. When one goes from sold out to in stock and its product page confirms the stock, it opens the card and clicks through to checkout, without waiting for the bot. GamesTheShop allows about 100 requests a minute per connection, so if the bot runs on the same internet connection use 2 s or more. On "too many requests" it pauses for 1 minute.
- **Amazon checked from your own browser (optional, fastest for Amazon):** Options → *👀 Check Amazon from this browser*. The extension loads the Amazon cards in its list from your home internet every few seconds (15 s by default, 5 s minimum) and opens Buy Now as soon as one goes from unavailable to in stock, without waiting for the bot's alert. Pages are loaded without your Amazon login. When the bot's alert for the same card arrives later, it isn't opened again. If Amazon shows a captcha it pauses for 5 minutes. Turn it on in one browser only. Every check downloads each page in the list, so a long list at a short interval uses a lot of data.
- **Several cards at once** (e.g. ₹1000, ₹2000, ₹3000, ₹4000): every card opens in its own tab. On GamesTheShop each tab goes on to checkout and the Paytm QR. On Amazon only the highest-value tab clicks through, because each Amazon UPI payment creates its own order; the others just open.
- **QR to Telegram (optional):** for GamesTheShop (Paytm) and Amazon UPI, choose **Send QR in DM** (the QR photo, pay from your phone) or **Pay manually** (only a notification saying which browser/profile/account has the QR, so you pay there). In DM mode the QR is sent to your Telegram chat as a photo, one per card. Set it up in Options → *Send QR to Telegram* with your bot token and the chat ID that `/extension` shows. Each photo says which browser/account it came from (the name you give the browser in Options) and the GamesTheShop mobile number, read from the signed-in account or typed in Options. The QR has a countdown (2 min by default) and is deleted from Telegram if not paid. Paid on your phone but the laptop page didn't move on? Tap **🔄 I paid – refresh & screenshot** under the QR: that browser reloads the payment tab and sends a screenshot of what it shows (or the usual ✅ if the fresh page says paid). When the countdown runs out, the tab is also reloaded once before the QR is deleted, so a payment the page missed is still reported. A successful payment sends ✅ with a screenshot of the result page; a failed one sends ❌. These go only to the chat ID set in Options (the owner); everyone else only gets stock alerts.
- **GamesTheShop by debit card (optional):** in Options set *Pay with → 💳 Debit card* and save the card once under **💳 Card details for instant checkout** (number, expiry, CVV optional). At checkout the extension opens Paytm's **Prepaid, Debit and Credit Cards** option, fills the Add New Card form (typing into the formatted boxes so the spaces and the `/` come out right) and, if the CVV is saved and *Press Pay Securely automatically* is on, presses **Pay Securely**. That opens your **bank's OTP page – nothing is charged until you enter the OTP**. Without the CVV saved it fills the rest and leaves the cursor in the CVV box for you. Telegram gets a 💳/🔐 message instead of a QR. Details are stored only in that browser profile, unencrypted, and are wiped if you revoke the browser from Telegram. If Paytm shows no card option it falls back to the QR.
- **Every purchase is reported to Telegram:** each tab the extension opens for a restock is watched for up to an hour. When it reaches an order-confirmation page ("Order placed", "Payment successful", Amazon's thank-you page…), the owner chat gets **✅ PURCHASE COMPLETE** with the store, card, account, mobile and order number (plus a screenshot if screenshots are allowed). This happens whatever the QR mode is, and also when you finished checkout by hand. Each tab is reported once. If a QR for that tab is still in Telegram, it's deleted and the usual ✅ PAYMENT SUCCESSFUL message is sent instead.
- **Flipkart:** opens the card and clicks **Buy Now** (or Add to cart → Place Order). It fills in the e-gift card email if the page asks for one, then **Deliver Here** → order summary **Continue** → **UPI**. By default it picks Flipkart's **UPI QR** and sends it to Telegram like Amazon / GamesTheShop (with the 🔄 refresh & screenshot button and ✅ after paying). Switch off *Flipkart: pay with UPI QR* in Options to have it enter your saved UPI ID, press Verify and Pay instead (a request to your UPI app, approved with your PIN). If Flipkart offers no QR it falls back to the UPI ID, or stops with UPI chosen. It never selects card, net banking or cash on delivery. If Flipkart says the card can't be bought, it stops and says so. With several cards in one alert, only the highest-value tab clicks through.
- **Other stores:** just opens the page.

Setup: send `/extension` to the bot (owner only). Load the `extension/` folder (`chrome://extensions` → Developer mode → **Load unpacked**); its setup screen opens by itself. Paste the **setup code** from `/extension`, fill in what it couldn't detect (browser, profile, account name, mobile) and press **Connect**. You get a ✅ message in Telegram. Use `/extension test <product link>` to check it.

**Pause from Telegram:** `/extension off` (or the ⏸ button under `/extension`) stops every connected browser from opening or clicking anything, and Telegram alerts keep going to everyone. `/extension on` (▶) starts them again; each browser confirms in Telegram. A browser that was offline picks up the current state when it reconnects.

**QR mode from Telegram:** the buttons under `/extension` (📷 QR in DM · 🔔 Pay manually · ⛔ QR off), or `/extension qr dm` / `manual` / `off`, set the QR mode in every connected browser at once. Each browser confirms in Telegram. You can still change it per browser in Options afterwards.

**Connected browsers:** tap 💻 under `/extension` (or `/extension browsers`) to see every browser that reported in the last 12 hours: account, mobile, browser, profile, version, QR mode, paused or not, and when it was last seen (🟢 = in the last 10 min). **🚫 Revoke** disconnects one browser: it wipes its connection and bot token and shows the setup screen, even if it was offline at the time. **⛔ Revoke ALL** disconnects every browser and switches to a new connection code, so old copies can't listen any more.

The bot sends restocks to a private, random [ntfy.sh](https://ntfy.sh) topic, and the extension listens there (free, no account). It only opens links on known store sites, and only clicks in tabs it opened itself. Its options include a price limit, per-store switches and an auto-click switch. Turn the push off with `extension_push: false`.

### Telegram commands
Tap the bot's **Menu** button, or type a command:
- `/menu`: your own ✅/🔕 button per store, **🔔 All on / 🔕 All off**, and switches for **sold-out alerts**, the **daily summary**, **WhatsApp** and **email**
  - **💳 Card values:** alerts only for the values you want, e.g. ₹2000 and above everywhere, or only ₹1000 on Amazon (a rule per store).
  - **🌙 Quiet hours:** no restock or sold-out alerts at night (e.g. 23:00–07:00, or `/quiet 23:30 06:45`). When they end you get **one message** with what you missed and whether it's still in stock. Stores you pick can still alert at night.
  - **📊 Weekly report** (Sundays at the daily-summary time, or any time with `/week`): restocks per store, how long they usually lasted, the busiest day and hour, which store sells out fastest. The owner's report also lists **what you bought**. **`/purchases`** (owner) shows every successful purchase with totals (today / 7 / 30 days / all), order IDs, paging and 7d/30d/All filters. Purchases are recorded when GamesTheShop shows an order as paid, and when the browser extension sees a successful payment (the two are merged).
  - With **pay in browser** on, the payment page stays queued for 15 minutes: if no browser is connected when you order, it opens (and the QR is sent) as soon as one connects. The 💻 button under the order message sends it again.
- `/panel` (owner): **everything in one message**: bot health, stock, extension on/pause, QR mode, browsers online, check speed and burst status, quiet hours, card values, weekly report and *Check all now*. Each button updates the same message and has a ⬅ Back.
  - **🔑 Commands:** choose which commands other people (👤) may use, and which work inside connected groups (👥 — `/status`, `/history`, `/besttime`, `/help`). Switched-off commands vanish from their Telegram command menu and answer *"switched off"* if typed. You always keep every command.
- **Join requests:** `/users` shows waiting, refused and blocked people, with how many times each asked. **❌ Deny** refuses someone and keeps them quiet; **🚫 Block** also stops the bot replying to them at all (for repeat requests), and **♻ Unblock** reverses it. The owner is only ever notified **once** per person, however many times they send `/start`.
  - **👑 Owner first – ⏳ Alert delays:** you always get alerts instantly; everyone else (and groups/channels) can wait 30 s – 10 min, set for all, per person, or per group. When the wait is over they only get cards that are still in stock; `/status` hides new stock from them for the same time.
  - **🔒 Private stores:** only you get their alerts; for everyone else the store doesn't exist (not in /menu, /status, /history, /besttime, /cycles, /health, reports or groups).
  - **Hidden owner:** owner commands only appear in your own command menu; anyone else typing them gets no reply (like an unknown command), and nothing in other people's messages mentions an owner.
- Switching a store off in **your** `/menu` (or limiting its card values) also stops the browser extension opening it.
- `/groups` (owner, also 📢 in `/panel`): post stock alerts to a **Telegram group or channel**. Tap **➕ Add to a group** (or channel), pick it in Telegram, done – the bot connects by itself and asks which stores to post. If someone else adds the bot to a group, it leaves and tells you. Each post has buy buttons; sold-out cards are crossed out and the post is **deleted when everything in it has sold out** (auto-delete can be switched off). Per group: stores, pause, auto-delete, 🧪 test, 🚫 disconnect (the bot leaves). Personal settings and the browser extension aren't affected.
- `/status`: what's in stock right now (and for how long)
- `/check`: check every store right now
- `/history`: restocks in the last 7 days and how long each lasted (`/history 30` for 30 days)
- `/besttime`: when each store usually restocks (needs 3+ restocks on 2+ days)
- `/health`: is each store being checked OK, version, auto-update status
- `/cycles`: how often each store is checked. The owner can tap a store to change it, or type `/cycle amazon 2m`, `/cycle amazon fast 30s` (priority cards), or `/cycle amazon default`
- `/whatsapp`: get alerts on WhatsApp too, via the free CallMeBot service; follow the steps it shows. `/whatsapp on|off|test|remove`
- `/email you@example.com`: get alerts by email too (the owner sets `SMTP_*` in `.env` first; see `.env.example`). `/email on|off|test|remove`
- `/users` (owner): who gets alerts; approve or remove people
- `/update` (owner): install the latest version now

**Adding people:** they open the bot in Telegram and tap **Start**. You (the chat ID in `.env`) get **Allow / Deny** buttons. Each person has their own `/menu` settings.

**Automatic messages:** restocks, sold-outs ("was in stock for 6 min"), a daily summary at `daily_summary_time` (IST), a warning when the bot was offline or asleep for more than `down_alert_minutes`, and auto-update notices (owner only).

**Auto-update:** every `auto_update_hours`, the bot runs `git pull`, reinstalls packages if needed and restarts itself. This only works in a git clone. If you edited a file the update changes (e.g. `config.yaml`), it skips the update and tells you. On Windows, re-run `install-autostart.ps1` once so the task can restart itself after updates.

### Useful commands
```bash
.venv/bin/python -m psnbot --list            # print every listing found right now + stock status
.venv/bin/python -m psnbot --test-telegram   # check the bot can message you
.venv/bin/python -m psnbot --once --dry-run  # one cycle, print alerts instead of sending
```
To change something, edit `config.yaml` (check intervals, stores, search terms, extra Flipkart or Amazon links), then run `sudo systemctl restart psn-bot`. If you edited the copy in `/opt/psn-stock-bot`, that's all. If you edited your clone, run `install.sh` again first.

## Amazon notes
- Amazon blocks its normal product page (`/dp/…`) and search for cloud server IPs, but not the mobile product page (`/gp/aw/d/…`), so the bot reads that. Alerts still link to the normal page.
- Search is blocked, so the bot can't find new listings by itself. To add one, paste the link (any format, including `amzn.in` share links) under `amazon.product_urls` in `config.yaml`.
- Listings under `amazon.fast_check` are also checked every `fast_interval_seconds` (60 s by default).
- If Amazon starts blocking the mobile page too, you'll get the ⚠️ "can't be checked" warning, never a false alert.

## Why some platforms aren't included
- **Blinkit:** no login is needed, but Cloudflare blocks cloud/data-center IPs (403). Run `.venv/bin/python -m psnbot --test-blinkit` on the machine that will run the bot. If it isn't blocked, set `blinkit.enabled: true`. If it is, run a second copy at home with only `blinkit` enabled; it can share the same Telegram chat.
- **Paytm, CRED:** app-only and need a logged-in account. Automating them breaks their terms and can get the account banned.

## Adding a store
**Shopify or WooCommerce shop:** no code needed. Add it under `stores:` in `config.yaml`:
```yaml
  myshop:
    {name: My Shop, url: "https://myshop.in", platform: auto, interval_seconds: 120}
```
Then run `.venv/bin/python -m psnbot --list`. It shows `[shopify]` or `[woocommerce]` and the cards it found, or `ERROR` if the shop uses another platform or blocks the server (then set `enabled: false`). To let the browser extension open its links, also add the shop's host to `ALLOWED_HOSTS` in `extension/background.js`.

**Any other store:** create `psnbot/stores/<name>.py` with a `Store` subclass whose `fetch()` returns a list of `Item`s. Then register it in `psnbot/stores/__init__.py` and add a section to `config.yaml`.
