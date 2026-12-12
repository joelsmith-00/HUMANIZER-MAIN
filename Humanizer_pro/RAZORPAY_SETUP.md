# Turning on Razorpay payments (Pro plan)

Students pay once through Razorpay and get **Pro** (no hourly tool limit) for a set number of days. Paying again adds
another period on top. Admins can still give Pro for free in the Admin tab.

The code is already in the project. You need keys from Razorpay and three server settings.

## 1. Get test keys (no KYC needed)

1. Sign up at <https://dashboard.razorpay.com> and make sure the dashboard is in **Test Mode** (toggle at the top).
2. Go to **Account & Settings → API Keys → Generate Key**.
3. Copy the **Key Id** (`rzp_test_...`) and the **Key Secret**. The secret is shown only once; keep it safe.

## 2. Add the settings to the backend

On Render: open your backend service → **Environment** → add:

| Key | Value |
|---|---|
| `RAZORPAY_KEY_ID` | `rzp_test_...` |
| `RAZORPAY_KEY_SECRET` | the Key Secret |
| `RAZORPAY_WEBHOOK_SECRET` | any long random text you choose (used in step 3) |
For local testing put the same lines in `backend/.env` (it is ignored by git). **Never** put the Key Secret or webhook
secret in the frontend or in a `VITE_` variable. The frontend gets the public Key Id from the server.

Save; Render restarts the service. The **Go Pro** tab now offers 10 days for ₹30, 20 days for ₹60, and 30 days for ₹100.
These plan values are server-defined; do not add `PRO_PRICE_INR` or `PRO_PLAN_DAYS`.

## 3. Add the webhook (recommended)

The app gives Pro as soon as Checkout reports success. The webhook covers students who close the tab before that.

1. Razorpay dashboard → **Account & Settings → Webhooks → Add New Webhook**.
2. Webhook URL: `https://YOUR-BACKEND.onrender.com/api/billing/webhook`
3. Secret: the same text you used for `RAZORPAY_WEBHOOK_SECRET`.
4. Active events: **payment.captured** and **order.paid**. Save.

Keep **automatic payment capture** on (Account & Settings → Payment Capture). It is on by default.

## 4. Test it

1. Sign in as a normal (non-admin) student and open **Go Pro**. It says "Test mode: no real money is taken".
2. Click **Pay with Razorpay** and pay with one of Razorpay's test methods (see "Test Card Details" / "Test UPI" in
   the Razorpay docs).
3. You should see "You are on Pro" with an end date, and every tab shows "Pro plan · unlimited".
4. As admin, the **Admin** tab lists the payment under **Pro payments** and the student as "Pro · paid · until …".

## 5. Go live (real money)

1. In the dashboard, complete **account activation** (KYC: PAN, bank account and business details).
   Razorpay also checks your website; it usually expects pages for Contact us, Terms and conditions, Privacy policy and
   Refund/cancellation policy.
2. Switch to **Live Mode**, generate live keys (`rzp_live_...`) and replace `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`.
3. Add the webhook again in Live Mode (test and live webhooks are separate).

## How it works

- `POST /api/billing/order` creates a Razorpay order for the signed-in user from the server-defined plan table. The
  selected plan id determines the amount and days; the browser cannot change those values.
- The browser opens Razorpay Checkout. Students can pay by UPI, card, netbanking or wallet.
- `POST /api/billing/verify` checks the signature with the Key Secret (HMAC-SHA256 of `order_id|payment_id`), checks the
  order belongs to this user, verifies the paid amount, then gives Pro for the plan's days (or adds to the time left).
- `POST /api/billing/webhook` checks `X-Razorpay-Signature` with the webhook secret and does the same for
  `payment.captured` / `order.paid`. A payment is never applied twice.
- With Supabase configured, the plan and end date are stored in the user's `app_metadata` (`plan`, `pro_until`,
  `last_payment_id`), which users cannot change. When Pro ends the user goes back to Free automatically.
- Card and UPI details never reach this server; Razorpay handles them.
