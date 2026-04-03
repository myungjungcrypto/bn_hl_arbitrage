"""Debug v3 - find WTIOIL/BRENTOIL on Hyperliquid by trying all possible API patterns."""
import asyncio
import aiohttp
import json

HL_API = "https://api.hyperliquid.xyz/info"


async def post_info(session, payload):
    try:
        async with session.post(HL_API, json=payload) as resp:
            if resp.status != 200:
                return None
            ct = resp.headers.get("content-type", "")
            if "json" in ct:
                return await resp.json()
            text = await resp.text()
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return None
    except Exception as e:
        return None


async def main():
    async with aiohttp.ClientSession() as session:

        # 1. Try direct coin names in allMids
        print("[1] Searching allMids for WTIOIL, BRENTOIL, and variations...")
        mids = await post_info(session, {"type": "allMids"})
        if isinstance(mids, dict):
            search_terms = ["WTIOIL", "BRENTOIL", "WTI", "BRENT", "OIL", "USOIL",
                            "wtioil", "brentoil", "wti", "brent"]
            for term in search_terms:
                if term in mids:
                    print(f"  FOUND exact key '{term}': ${mids[term]}")

            # Search as substring in ALL keys
            for k, v in mids.items():
                k_upper = k.upper()
                if any(t in k_upper for t in ["WTIOIL", "BRENTOIL", "USOIL"]):
                    print(f"  FOUND substring match '{k}': ${v}")

            # Find ALL keys with price $105-$115
            print("\n  Keys with price $105-$115:")
            for k, v in sorted(mids.items()):
                try:
                    price = float(v)
                    if 105 < price < 115:
                        print(f"    {k}: ${price:.2f}")
                except ValueError:
                    pass

        # 2. Get ALL perps from metaAndAssetCtxs and search by markPx
        print("\n[2] metaAndAssetCtxs - perps with markPx $105-$115...")
        meta = await post_info(session, {"type": "metaAndAssetCtxs"})
        if isinstance(meta, list) and len(meta) == 2:
            universe = meta[0]["universe"]
            ctxs = meta[1]
            for i, (m, ctx) in enumerate(zip(universe, ctxs)):
                px = float(ctx.get("markPx", 0))
                if 105 < px < 115:
                    print(f"  [{i}] {m.get('name')}: markPx=${px:.2f}, funding={ctx.get('funding')}")
                # Also search by name
                name = m.get("name", "").upper()
                if any(t in name for t in ["OIL", "WTI", "BRENT", "CRUDE", "CL"]):
                    print(f"  [{i}] {m.get('name')}: markPx=${px:.2f} (name match)")

        # 3. Try the perp deploy info endpoint
        print("\n[3] Trying to get builder perp deployment info...")
        for payload in [
            {"type": "deployInfo"},
            {"type": "builderInfo"},
            {"type": "tokenDetails", "tokenId": "WTIOIL"},
            {"type": "perpDetails", "coin": "WTIOIL"},
            {"type": "perpDetails", "coin": "@265"},
        ]:
            data = await post_info(session, payload)
            if data:
                print(f"  {payload}: {json.dumps(data)[:300]}")

        # 4. Try trade.xyz specific API
        print("\n[4] Trying trade.xyz API endpoints...")
        trade_urls = [
            "https://api.trade.xyz/info",
            "https://trade.xyz/api/info",
        ]
        for url in trade_urls:
            try:
                async with session.post(url, json={"type": "allMids"}) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if isinstance(data, dict):
                            for k, v in data.items():
                                k_upper = k.upper()
                                if any(t in k_upper for t in ["OIL", "WTI", "BRENT", "CL"]):
                                    print(f"  {url} - FOUND '{k}': ${v}")
                            # Price range
                            for k, v in data.items():
                                try:
                                    if 105 < float(v) < 115:
                                        print(f"  {url} - price match '{k}': ${v}")
                                except ValueError:
                                    pass
                    else:
                        print(f"  {url}: HTTP {resp.status}")
            except Exception as e:
                print(f"  {url}: {e}")

        # 5. Check if PAXG is in the list (gold ~$3000+, known commodity on HL)
        # to understand the naming pattern for commodities
        print("\n[5] Known commodities in allMids (PAXG etc)...")
        if isinstance(mids, dict):
            for k, v in mids.items():
                if k.upper() in ["PAXG", "GOLD", "SILVER", "XAU", "XAG"]:
                    print(f"  {k}: ${v}")

        # 6. Show all non-@ keys with price $105-$115
        print("\n[6] Non-@ keys with price $105-$115:")
        if isinstance(mids, dict):
            for k, v in sorted(mids.items()):
                if not k.startswith("@"):
                    try:
                        price = float(v)
                        if 105 < price < 115:
                            print(f"  {k}: ${price:.2f}")
                    except ValueError:
                        pass


asyncio.run(main())
