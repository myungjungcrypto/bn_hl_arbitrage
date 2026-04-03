"""Diagnostic script to check Hyperliquid API responses for oil perps."""
import asyncio
import aiohttp
import json

HL_API = "https://api.hyperliquid.xyz/info"


async def post_info(session, payload):
    async with session.post(HL_API, json=payload) as resp:
        print(f"\n{'='*60}")
        print(f"Request: {json.dumps(payload)}")
        print(f"Status: {resp.status}")
        data = await resp.json()
        return data


async def main():
    async with aiohttp.ClientSession() as session:
        # 1. Check allMids for oil-related keys
        print("\n[1] allMids - searching for oil/CL/BRENT related keys...")
        mids = await post_info(session, {"type": "allMids"})
        if isinstance(mids, dict):
            oil_keys = {k: v for k, v in mids.items()
                        if any(x in k.upper() for x in ["CL", "OIL", "BRENT", "WTI", "CRUDE", "BZ"])}
            print(f"Oil-related keys found: {json.dumps(oil_keys, indent=2)}")
            print(f"\nTotal keys: {len(mids)}")
            print(f"First 30 keys: {list(mids.keys())[:30]}")
        else:
            print(f"Unexpected response type: {type(mids)}")

        # 2. Check standard metaAndAssetCtxs
        print("\n[2] metaAndAssetCtxs (standard perps)...")
        meta = await post_info(session, {"type": "metaAndAssetCtxs"})
        if isinstance(meta, list) and len(meta) == 2:
            universe = meta[0]["universe"]
            oil_perps = [(i, m) for i, m in enumerate(universe)
                         if any(x in m.get("name", "").upper() for x in ["CL", "OIL", "BRENT", "WTI", "CRUDE", "BZ"])]
            print(f"Oil perps in standard universe: {oil_perps}")
            print(f"Total perps: {len(universe)}")
            print(f"Last 10 names: {[m['name'] for m in universe[-10:]]}")

        # 3. Check builder metaAndAssetCtxs with builder="xyz"
        print("\n[3] metaAndAssetCtxs with builder='xyz'...")
        builder_meta = await post_info(session, {"type": "metaAndAssetCtxs", "builder": "xyz"})
        if isinstance(builder_meta, list) and len(builder_meta) == 2:
            b_universe = builder_meta[0]["universe"]
            oil_b = [(i, m) for i, m in enumerate(b_universe)
                     if any(x in m.get("name", "").upper() for x in ["CL", "OIL", "BRENT", "WTI", "CRUDE", "BZ"])]
            print(f"Oil perps in xyz builder: {oil_b}")
            print(f"Total builder perps: {len(b_universe)}")
            if oil_b:
                for idx, m in oil_b:
                    ctx = builder_meta[1][idx]
                    print(f"\n  {m['name']}: markPx={ctx.get('markPx')}, funding={ctx.get('funding')}, OI={ctx.get('openInterest')}")
            print(f"All builder coin names: {[m['name'] for m in b_universe]}")
        else:
            print(f"Response: {json.dumps(builder_meta)[:500] if builder_meta else 'None'}")

        # 4. Try with builder address (xyz might need the actual address)
        # Try "0x" prefixed builder addresses or other formats
        print("\n[4] Trying other builder formats...")
        for builder_val in ["0x78e10644b2e35b0166bDF42ec35453671eA3a41a", "xyz.trade"]:
            data = await post_info(session, {"type": "metaAndAssetCtxs", "builder": builder_val})
            if isinstance(data, list) and len(data) == 2:
                names = [m["name"] for m in data[0]["universe"]]
                print(f"  builder='{builder_val}': {len(names)} perps, names={names[:10]}")
            else:
                print(f"  builder='{builder_val}': {type(data).__name__} response")

        # 5. Check spotMetaAndAssetCtxs
        print("\n[5] spotMetaAndAssetCtxs...")
        spot = await post_info(session, {"type": "spotMetaAndAssetCtxs"})
        if isinstance(spot, list) and len(spot) >= 2:
            tokens = spot[0].get("tokens", [])
            oil_tokens = [t for t in tokens
                          if any(x in t.get("name", "").upper() for x in ["CL", "OIL", "BRENT", "WTI", "CRUDE", "BZ"])]
            print(f"Oil tokens in spot: {oil_tokens}")
            print(f"Total spot tokens: {len(tokens)}")


asyncio.run(main())
