# An example review

The demo in the [README](../README.md) replays this run of `/stoker:review`. The texts are the ones the run produced.
In the demo, waiting time is shortened, long lines and paths are cut, and only part of the output is shown.

The repository is a small shop made for the example. Its branch `feat/coupons` adds coupons to the checkout, and its
three tests pass. Neither Claude nor the delegate was told that the code had defects. The run was recorded without
interaction (`claude -p`), and Claude was asked for a short verdict in English.

- Delegate: `gpt-6.2-sol`, effort high, read-only, 75 seconds, estimated cost $0.18.
- Whole run, Claude included: 1 minute 44 seconds.

## The code under review

`shop/coupons.py`

```python
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


class CouponError(ValueError):
    pass


@dataclass
class Coupon:
    code: str
    percent: int = 0
    amount: Decimal = Decimal(0)
    expires: date | None = None
    max_uses: int | None = None
    used: int = 0

    def apply(self, total: Decimal) -> Decimal:
        return total - total * self.percent / 100 - self.amount


class CouponBook:
    def __init__(self, coupons: list[Coupon]):
        self._coupons = {coupon.code.upper(): coupon for coupon in coupons}

    def redeem(self, code: str, today: date) -> Coupon:
        coupon = self._coupons.get(code.strip().upper())
        if coupon is None:
            raise CouponError(f"unknown coupon {code}")
        if coupon.expires and today > coupon.expires:
            raise CouponError(f"coupon {code} has expired")
        if coupon.max_uses and coupon.used > coupon.max_uses:
            raise CouponError(f"coupon {code} is used up")
        coupon.used += 1
        return coupon
```

`shop/checkout.py`

```python
from datetime import date
from decimal import Decimal
from typing import Callable, Iterable

from shop.cart import Cart
from shop.coupons import CouponBook


def checkout(cart: Cart, charge: Callable[[Decimal], str], codes: Iterable[str] = (),
             book: CouponBook | None = None, today: date | None = None) -> str:
    """Apply the coupons, charge the cart and return the payment id."""
    if not cart.lines:
        raise ValueError("empty cart")
    total = cart.total()
    if book is not None:
        for code in codes:
            total = book.redeem(code, today or date.today()).apply(total)
    return charge(total.quantize(Decimal("0.01")))
```

## Claude's verdict

Claude ran the tests, delegated the review, tried the edge cases itself, then read the report and answered:

```text
Verdict: feat/coupons (b5bd550) is not ready for a pull request. The 3 tests pass but miss every case below.
Fix first (we both found 1-4, and I reproduced them):
1. shop/coupons.py:20: a discount above the total charges a negative amount (€20 cart, €30 coupon: -10.00). Cap at 0 or refuse.
2. shop/coupons.py:33: the limit is off by one (max_uses=1 works twice), and max_uses=0 means unlimited. Use `max_uses is not None and used >= max_uses`.
3. shop/checkout.py:17: a declined payment or an invalid second code still uses up the coupon. Validate all codes first and count uses only after payment.
4. shop/checkout.py:15: codes passed without a book are silently ignored and full price is charged. Raise an error.
Decide: the same code twice stacks (€20 becomes 16.20), and code order changes the price (13.00 or 13.50).
Found by the delegate alone, confirmed by reading: negative percentages raise the price, and a code registered with spaces can never be redeemed. Both are minor, as they need a badly defined coupon.
Found by me alone: no extra defect. Discarded: nothing, and no disagreement to settle.
Delegate: gpt-6.2-sol, finished ok in 75s, estimated cost 0.18. Nothing was changed, committed or pushed.
```

## The delegate's report

### Conclusion
**Not ready for PR.** Checkout can pass a negative amount to the payment callback, silently charge full price when coupon codes are supplied without a book, and accept coupons beyond their usage limits.

### Findings
1. **High: Discounts can produce a negative charge.** `shop/coupons.py:19–20`, `shop/checkout.py:17–18`. A €10 cart with a €15 coupon calls `charge(Decimal("-5.00"))`. The payable amount should be €0.00 if the discount is capped, or checkout should reject the coupon before calling `charge`. Apply the chosen rule when calculating the discounted total.
2. **High: Codes are silently ignored without a coupon book.** `shop/checkout.py:9–18`. A €20 cart submitted with `["TEN"]` and no book charges €20.00 without evaluating the code. Reject nonempty codes without a book before charging; keep ordinary checkout with no codes unchanged.
3. **High: Usage limits are enforced one redemption late, and zero means unlimited.** `shop/coupons.py:33–35`. With `max_uses=1`, a second checkout still gets the discount; with `max_uses=0`, even the first gets it. Reject when `max_uses is not None and used >= max_uses`.
4. **High: A failed checkout can spend a coupon.** `shop/checkout.py:15–18`, `shop/coupons.py:27–36`. With `["SAVE", "UNKNOWN"]`, `SAVE.used` increments even though checkout raises and never calls `charge`. A payment callback that definitively fails also leaves the increments in place. Validate all codes and calculate the total before consuming uses; ensure a definite payment failure leaves the counts unchanged.
5. **Medium: Negative discounts increase the charge.** `shop/coupons.py:11–20`. A coupon with `percent=-10` makes a €20 cart cost €22.00. Reject percentages outside 0–100 and negative or non-finite fixed amounts before checkout can apply them.
6. **Medium: Code registration and lookup normalize differently.** `shop/coupons.py:24–30`. A coupon registered as `" SAVE "` cannot be redeemed even with the same string. Apply the same normalization on both paths and reject duplicate normalized keys rather than silently replacing a coupon.

**Design questions:** `shop/checkout.py:15–17` applies codes in input order, including repeats. Specify whether repeats are allowed and whether fixed and percentage discounts have a defined order. `shop/coupons.py:31–32` accepts a coupon on its expiry date; confirm that the date is inclusive.

### Recommendations
Add regression tests that assert both the amount passed to `charge` (or that it was never called) and the final usage counts. Cover excessive and invalid discounts, codes without a book, limits of zero and one, a later invalid code, definite payment failure, and code normalization. Add expiry-day and stacking tests once those rules are agreed. `tests/test_checkout.py:11–31` currently covers only regular checkout, one percentage discount, and a coupon already past expiry.

### Uncertainties
Reviewed the requested diff at `b5bd550` and read `shop/cart.py`. The brief reports three passing tests; I did not rerun them in read-only mode. The payment callback contract does not say whether an exception can occur after a successful charge, so an ambiguous payment outcome should not trigger an automatic rollback.

### To remember
Checkout uses `Decimal` euros and quantizes to cents immediately before calling `charge`.
Coupon usage is mutable, in-memory state on each `Coupon` instance.
