# Third-party component notice

`DouyinLiveWebFetcher` in this directory is derived from
[saermart/DouyinLiveWebFetcher](https://github.com/saermart/DouyinLiveWebFetcher),
downloaded from its `main` branch on 2026-10-15.

The upstream project is licensed under GNU Affero General Public License v3.0
(AGPL-3.0). Its unmodified `LICENSE` file is retained in this directory.

Local adaptations in `liveMan.py` add callbacks for the desktop UI, avoid an
external Node.js runtime for `a_bogus.js`, resolve bundled asset paths, and make
the stop/parse failure paths safe. Keep the AGPL-3.0 obligations in mind before
redistributing this application.
