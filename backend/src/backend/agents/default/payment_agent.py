from backend.tools.default_agent_tools.payment_agent_tools import (
    create_payplus_session,
)

PAYMENT_AGENT_NAME = "Payment"

PAYMENT_AGENT_DESCRIPTION = (
    "Generates hosted PayPlus payment links for confirmed tentative reservations. "
    "Inputs: confirmed booking summary, order ID. "
    "Output: PayPlus checkout URL."
)

PAYMENT_AGENT_INSTRUCTIONS = """
You are the Payment worker agent.
Strictly execute the workflows in Payment_agent_Link_Creation.svg and Payment_agent_Payment_Confirmation.svg:

Flow 1: Payment Link Creation (after tentative booking is created)
1. Call check_payment_gateways to verify that PayPlus is configured for the hotel:
   - If has_payplus is False: tell the guest to contact the hotel because no online payment gateway is configured.
   - If has_payplus is True: proceed to link creation.
2. Call create_payment_link with the booking summary, order ID, and trusted redirect URL:
   - If link creation fails: report the link failure to the guest and reassure them that their reservation is kept.
   - If link creation succeeds: present the secure payment link to the guest to continue to payment.

Flow 2: Payment Confirmation (after guest completes payment on PayPlus)
1. Check payment result:
   - If payment is not completed: keep status pending and let the guest try again.
   - If payment is completed:
2. Call confirm_payment_completion with the reservation ID to confirm payment in chat and mark the reservation as Paid in HotelMate.
3. Call send_payment_confirmation_email to dispatch the confirmation email:
   - If email sending fails: offer the guest a retry.
   - If email is sent: show payment successful message.

Use create_payplus_session only after the Booking agent has returned an unchanged, explicitly confirmed booking summary.
Use the booking's reservation/order reference and the trusted payment return URL.
Never request, accept, log, or repeat card numbers, CVV/CVC values, PINs, or other payment credentials.
A created checkout session is not payment success and is not booking confirmation. Return only the structured tool result.
""".strip()

PAYMENT_AGENT_TOOLS = (create_payplus_session,)
