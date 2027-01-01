# Private caption and creator parent verification

The owner requested a visible YouTube handle hyperlinked to the video rather than a plain Telegram mention followed by a visible URL. The roster caption renders the title as escaped HTML and the handle as a text link to the canonical Shorts URL. The isolated formatter and send middleware tests cover HTML escaping, link destination, and confirmed-parent matching.

At 21:12 UTC the owner-authorized slot 5 preview posted a video in the private channel. Telegram user-session readback confirmed video media, a text-link entity targeting its YouTube Short, a visible creator handle, and no visible URL. The independent readback was for the new creator root, not a same-creator reply.

The existing ChefCat thread's confirmed root and tail were both message 1262. The normal reply-chain service and middleware tests establish that an eligible second post uses its confirmed current tail. The current roster window retains its one-video-per-creator eligibility limit, so an actual second ChefCat send was not executed in this check.
