---
id: generative-ai-service-duties
title_ru: "Сервис с генеративной моделью — уведомление о правах на результаты и пометка ИИ"
title_en: "A generative AI service tells users who owns the results and lets them mark AI output"
reqs: [ru:obyazannosti-servisa-generativnogo-ii-243-fz]
basis: interpretation
features: [tech.generative_ai]
always: false
products: []
stacks: []
---

# A generative AI service tells users who owns the results and lets them mark AI output

*Сервис с генеративной моделью — уведомление о правах на результаты и пометка ИИ*

## Why

A service that gives users the use of a large foundation model has to tell them who holds the rights to the results and how they can access, use and keep them, and a user who creates audio or visual material with the model gets a way to place a notice that AI was used (the requirement in `reqs` above). Whether a product that calls someone else's model through an API is such a service is a reading of the law, not a settled point, and the duties concern only models that meet the requirement's definition of a large foundation model. Building the notice in costs little either way.

## Incorrect

```tsx
<PromptInput onSubmit={generate} />
```

## Correct

```tsx
<p>
  Кому принадлежат права на результаты и как их сохранить — <a href="/legal/terms#ai-results">в условиях</a>
</p>
<PromptInput onSubmit={generate} />
{result.kind !== 'text' && <Checkbox label="Пометить: создано с применением ИИ" />}
```

## In your stack

- No stack guide has a section for it yet: put the notice next to the generation UI before the first request, describe the rights and the export or history of results in the terms, and offer the AI label on images, audio and video.
