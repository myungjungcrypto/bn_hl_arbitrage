"""Debug v4 - dump dex=xyz universe to find exact oil perp names."""
import asyncio
import aiohttp
import json

HL_API = "https://api.hyperliquid.xyz/info"


async def main():
    async with aiohttp.ClientSession() as session:
        # 1. dex=xyz metaAndAssetCtxs - dump ALL names and prices in $100-$120 range
        print("[1] metaAndAssetCtxs with dex='xyz' - ALL perps:")
        async with session.post(HL_API, json={"type": "metaAndAssetCtxs", "dex": "xyz"}) as resp:
            data = await resp.json()

        if isinstance(data, list) and len(data) == 2:
            universe = data[0]["universe"]
            ctxs = data[1]
            print(f"Total perps: {len(universe)}")

            # Show perps with price $100-$120
            print(f"\nPerps with markPx $100-$120:")
            for i, (m, ctx) in enumerate(zip(universe, ctxs)):
                px = float(ctx.get("markPx", 0))
                if 100 < px < 120:
                    print(f"  [{i}] {m.get('name')}: markPx=${px:.2f}, funding={ctx.get('funding')}")

            # Search for oil keywords in names
            print(f"\nPerps with OIL/WTI/BRENT/CL/CRUDE in name:")
            for i, (m, ctx) in enumerate(zip(universe, ctxs)):
                name = m.get("name", "")
                if any(kw in name.upper() for kw in ["OIL", "WTI", "BRENT", "CL", "CRUDE", "BZ"]):
                    px = float(ctx.get("markPx", 0))
                    print(f"  [{i}] {name}: markPx=${px:.2f}")

            # Dump last 30 names (newer perps tend to be at the end)
            print(f"\nLast 50 perp names:")
            for i, m in enumerate(universe[-50:]):
                idx = len(universe) - 50 + i
                px = float(ctxs[idx].get("markPx", 0))
                print(f"  [{idx}] {m.get('name')}: ${px:.2f}")
        else:
            print(f"Unexpected response: {str(data)[:300]}")

        # 2. Try without dex parameter for comparison
        print(f"\n[2] Standard metaAndAssetCtxs (no dex) - perps $100-$120:")
        async with session.post(HL_API, json={"type": "metaAndAssetCtxs"}) as resp:
            data2 = await resp.json()
        if isinstance(data2, list) and len(data2) == 2:
            u2 = data2[0]["universe"]
            c2 = data2[1]
            print(f"Total: {len(u2)}")
            for i, (m, ctx) in enumerate(zip(u2, c2)):
                px = float(ctx.get("markPx", 0))
                if 100 < px < 120:
                    print(f"  [{i}] {m.get('name')}: markPx=${px:.2f}")

        # 3. Check if dex=xyz returns different results than no dex
        if isinstance(data, list) and isinstance(data2, list):
            names1 = set(m.get("name") for m in data[0]["universe"])
            names2 = set(m.get("name") for m in data2[0]["universe"])
            diff = names1 - names2
            print(f"\n[3] Perps ONLY in dex=xyz (not in standard): {diff}")
            diff2 = names2 - names1
            print(f"Perps ONLY in standard (not in dex=xyz): {diff2}")


asyncio.run(main())
