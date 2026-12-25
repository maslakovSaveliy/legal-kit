---
id: form-policy-link-or-notice
title_ru: "У формы с ПДн — ссылка на политику или уведомление"
title_en: "Every personal-data form links to the privacy policy"
reqs: [ru:informirovanie-pri-sbore-pdn, ru:politika-obrabotki-pdn]
basis: interpretation
features: [forms.contact, forms.registration, forms.generic, commerce.checkout, commerce.services_booking]
always: false
products: []
stacks: [nextjs, static-html]
---

# Every personal-data form links to the privacy policy

*У формы с ПДн — ссылка на политику или уведомление*

## Why

That the operator publishes its policy is a norm (`ru:politika-obrabotki-pdn`). That a link next to every form is the way to have it on the pages that collect data is a reading of that norm. The information about the processing itself is given when the person asks for it (`ru:informirovanie-pri-sbore-pdn`); a short notice at the form answers most of those questions in advance.

## Incorrect

```html
<form action="/lead"><input name="phone"><button>Send</button></form>
```

## Correct

```html
<form action="/lead"><input name="phone">
  <p>Телефон нужен, чтобы ответить на заявку. <a href="/legal/privacy">Политика обработки персональных данных</a></p>
  <button>Отправить</button></form>
```

## In your stack

- [nextjs](../stacks/nextjs.md#consent-checkbox-in-forms)
- [static-html](../stacks/static-html.md#consent-checkbox-in-forms)
