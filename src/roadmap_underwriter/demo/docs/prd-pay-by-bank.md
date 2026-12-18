# PRD: Pay by bank

## Problem

Card payments cost our customers 1.5–2.9% per transaction. For a business invoicing £20k a month that is up to £580 a month in fees. Bank transfers are free but slow and error-prone, because customers mistype references.

## Solution

Use an open-banking payment initiation provider to add a "Pay by bank" link to every invoice. The payer picks their bank, approves in their banking app, and the payment arrives with the correct reference, so reconciliation is automatic.

## Delivery

The Payments squad will integrate one provider. The provider's sandbox is well documented, so we expect integration to be straightforward. Estimate: six weeks including provider onboarding and compliance review.

## Success metrics

- 25% of paid invoices use Pay by bank within three months of launch
- Median time-to-payment falls by two days for invoices with the link

## Risks

Payers may not trust an unfamiliar payment screen. Some business banks have poor open-banking app support.
