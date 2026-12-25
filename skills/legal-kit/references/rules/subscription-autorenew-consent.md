---
id: subscription-autorenew-consent
title_ru: "Автопродление — с отдельным согласием и уведомлениями"
title_en: "Auto-renewal needs its own consent and notices"
reqs: [ru:avtospisaniya-po-podpiskam]
basis: interpretation
features: [commerce.subscription, commerce.trial, mobile.iap]
always: false
products: []
stacks: [nextjs]
---

# Auto-renewal needs its own consent and notices

*Автопродление — с отдельным согласием и уведомлениями*

## Why

The law does not ask for a separate consent to auto-renewal or for a notice before a charge: both are a careful reading that lowers the risk of a dispute. What the law does require is that the service accepts the consumer's refusal to use saved payment details and stops charging them (`ru:avtospisaniya-po-podpiskam`).

## Incorrect

```ts
await billing.subscribe(user, plan, { autoRenew: true }) // implied
```

## Correct

```ts
if (form.autoRenewConsent) await billing.subscribe(user, plan, { autoRenew: true })
```

## In your stack

- [nextjs](../stacks/nextjs.md#consent-checkbox-in-forms)
