# Optional hosted search on the meshpool gateway (spec, not built)

Status: proposal for the owner. It costs money, so nothing here is switched on.

## Why

The app already searches with no key: three hosted keyless services (You.com, Tavily, Context.dev), then scraped engines
(Bing, Yahoo, Brave, ddgs), then open data (news, scholarly works, FRED, World Bank, exchange rates). Each keyless service
limits a network per day, and the scraped engines throttle after about 50 quick queries. A customer who researches a lot
will meet those limits. A meshpool-hosted endpoint on the existing llm.meshpool.ai gateway would remove them for paying
customers without asking anyone to create an account elsewhere.

## Shape

- `POST https://llm.meshpool.ai/v1/search`, body `{"query": str, "n": 1..20, "recency": "day|week|month|year|"}`.
- Same auth as model calls (the customer's meshpool token). Response rows match what `web.search` returns:
  `{"title", "url", "snippet", "date"}`.
- The gateway holds one server-side key (Brave Search API or Tavily, to be chosen on price and terms) and never sends it
  to the client.
- App side: one more engine, `_meshpool_search`, placed first in the hosted tier when a meshpool token is configured;
  setting `MH_MESHPOOL_SEARCH=0` turns it off. On 402/429 it rests like the other hosted engines.

## Cost and limits (to be confirmed against current price lists before launch)

- Cost per search is one provider call. Cache answers on the gateway for 10 minutes keyed on query, n and recency: the
  agent repeats queries often and the same customers research the same companies.
- Per customer: a daily cap (for example 300 searches) and a per-minute cap, returned as `X-RateLimit-*` headers, so one
  runaway agent cannot spend the budget. Count a search against the plan's usage, like a model call.
- Provider terms to check: whether results may be cached, shown to a model and quoted; Brave and Tavily both sell API
  plans for this use, but caching and redistribution clauses differ.

## Privacy

Queries leave the customer's machine for the gateway and the provider. State this in the app's data notice. No page
content is sent, only the query text. Turning the endpoint off leaves the keyless path in place.

## Not included

- No page-fetch proxy. Reading blocked pages through a third party sends the page address to that party and is a
  different decision.

## Decision needed

1. Provider: Brave Search API or Tavily (price per 1,000 searches, caching terms).
2. Included daily search allowance per plan.
3. Whether the endpoint is on by default for paid plans.
