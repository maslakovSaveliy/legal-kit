---
id: store-generative-ai
title_ru: "ИИ в мобильном приложении — жалоба на ответ и разрешение на передачу данных"
title_en: "AI in a mobile app: report offensive output and ask before sending data to a third-party AI"
reqs: [ru:pravila-storov-generativnyy-ii]
basis: platform
features: [tech.generative_ai]
always: false
products: [ios, android]
stacks: []
---

# AI in a mobile app: report offensive output and ask before sending data to a third-party AI

*ИИ в мобильном приложении — жалоба на ответ и разрешение на передачу данных*

## Why

App stores require an app that generates content with AI to let users report or flag offensive output without leaving the app, and to say plainly that personal data goes to a third-party AI and get explicit permission before it is sent; these are store rules, not Russian law (`ru:pravila-storov-generativnyy-ii`).

## Incorrect

```tsx
<Text>Нашли ошибку в ответе? Напишите на почту поддержки</Text>
await ai.chat({ messages, user: profile })
```

## Correct

```tsx
<Button title="Пожаловаться на ответ" onPress={() => reportOutput(message.id)} />
if (await askPermission('Сообщения передаются ИИ-провайдеру <название>')) {
  await ai.chat({ messages })
}
```

## In your stack

- No stack guide has a section for it yet: the report button sits on every generated message or image, and the permission screen names the AI provider before the first request.
