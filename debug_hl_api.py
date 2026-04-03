"""Diagnostic script v2 - find oil perps among @ indexed builder coins."""
import asyncio
import aiohttp
import json

HL_API = "https://api.hyperliquid.xyz/info"


async def post_info(session, payload):
    async with session.post(HL_API, json=payload) as resp:
        return await resp.json()


async def main():
    async with aiohttp.ClientSession() as session:
        # 1. Get allMids and filter @ keys with oil-range prices ($50-$150)
        print("[1] allMids - @ prefixed keys with oil-range prices ($50-$150)...")
        mids = await post_info(session, {"type": "allMids"})
        at_keys = {}
        for k, v in mids.items():
            if k.startswith("@"):
                price = float(v)
                if 50 < price < 150:
                    at_keys[k] = v
        print(f"@ keys in oil price range: {json.dumps(at_keys, indent=2)}")

        # 2. Show ALL @ keys and prices
        print(f"\n[2] ALL @ prefixed keys ({sum(1 for k in mids if k.startswith('@'))} total):")
        for k, v in sorted(mids.items()):
            if k.startswith("@"):
                print(f"  {k}: ${float(v):.2f}")

        # 3. Try perpMeta endpoint for builder perps
        print("\n[3] Trying perpMeta for builder perps...")
        for endpoint_type in ["perpMeta", "meta"]:
            data = await post_info(session, {"type": endpoint_type})
            if isinstance(data, dict):
                universe = data.get("universe", [])
                print(f"  {endpoint_type}: {len(universe)} perps")
                oil = [m for m in universe if any(x in m.get("name","").upper() for x in ["CL","OIL","BRENT","WTI","CRUDE"])]
                if oil:
                    print(f"  Oil perps: {oil}")

        # 4. Try to get info for specific @ indices that match oil prices
        # WTI ~$65, Brent ~$68 range currently
        print("\n[4] Checking @ keys details via assetCtxs...")
        # Get the full universe to map index to name
        meta = await post_info(session, {"type": "metaAndAssetCtxs"})
        if isinstance(meta, list) and len(meta) == 2:
            universe = meta[0]["universe"]
            n_standard = len(universe)
            print(f"  Standard perps count: {n_standard}")

            # @ keys are likely index > n_standard (builder perps)
            for k, v in at_keys.items():
                idx = k[1:]  # remove @
                print(f"  {k} = ${float(v):.2f} (index {idx})")

        # 5. Try perpMetaAndAssetCtxs (different from metaAndAssetCtxs)
        print("\n[5] Trying various API endpoints for builder perps...")
        for payload in [
            {"type": "perpMetaAndAssetCtxs"},
            {"type": "allAssetCtxs"},
            {"type": "universe"},
        ]:
            data = await post_info(session, payload)
            if data and not isinstance(data, str):
                print(f"  {payload['type']}: got {type(data).__name__}, len={len(data) if hasattr(data,'__len__') else 'N/A'}")
            else:
                print(f"  {payload['type']}: {str(data)[:100]}")

        # 6. Try clearinghouseState or similar for builder perps info
        print("\n[6] Trying to enumerate builder perps via different methods...")
        # The @N format in allMids suggests these are builder perp indices
        # Let's find the mapping by checking perp info
        data = await post_info(session, {"type": "perpMetaAndAssetCtxs"})
        if isinstance(data, list) and len(data) == 2:
            all_universe = data[0].get("universe", [])
            all_ctxs = data[1]
            print(f"  perpMetaAndAssetCtxs: {len(all_universe)} perps")
            oil = [(i, m) for i, m in enumerate(all_universe)
                   if any(x in m.get("name","").upper() for x in ["CL","OIL","BRENT","WTI","CRUDE","BZ","USOIL"])]
            if oil:
                print(f"  Oil perps found: {oil}")
                for idx, m in oil:
                    if idx < len(all_ctxs):
                        print(f"    {m}: ctx={all_ctxs[idx]}")
            # Also show perps with markPx in oil range
            print(f"\n  Perps with markPx in $50-$150 range:")
            for i, (m, ctx) in enumerate(zip(all_universe, all_ctxs)):
                px = float(ctx.get("markPx", 0))
                if 50 < px < 150:
                    print(f"    [{i}] {m.get('name','?')}: markPx=${px:.2f}")


asyncio.run(main())
