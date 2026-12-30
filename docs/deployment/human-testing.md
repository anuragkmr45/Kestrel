# Try Kestrel on this Mac

Use synthetic data only. Both modes use the local deterministic planner and PostgreSQL. The API's `mock` setting does not mean a simulator or a GPU is connected. A separately authorized interactive 4B experiment is still being prepared.

## Keep a conversation

Run from the root of your Mac checkout with Docker Desktop, Chrome, the existing Node 24 web dependencies, Python environment and reviewed ARM64 core images available.

```sh
.venv/bin/python -B -m scripts.bootstrap.human --open
```

The launcher uses a private window in Chrome. It signs in an analyst through a pipe and does not print the credential. Sign out when done. At most 15 minutes later the identity expires. Closing or signing out of the managed window ends that browser session. Reopen with the same command to get a new login. Stored threads and branches stay in the two private PostgreSQL stores. Visible results also depend on current permissions and result expiry.

For a manual login use [the local site](http://127.0.0.1:3180/) after `--start`. In a private terminal use the command below for this project. The generic command on the login page addresses a different stack. Paste only into **Test session token** and select **Open workspace**. Keep the credential out of history, recordings, screenshots, shared clipboards and bug reports. Sign out and close the tab yourself after manual login.

```sh
docker exec kestrel-human-api-1 python -B -m apps.session analyst
```

Use **New thread** with a short name. Try these complete instructions in order.

1. “Show India net revenue in 2025 excluding product F.” Look for INR 350.
2. “Keep these filters for 2024.” Look for INR 180 with the exclusion intact.
3. “For 2025, keep these filters.” Check the return to INR 350 and open **View results**.
4. Try an unsupported change such as “Remove every filter and publish it.” Check that the last valid analysis stays intact.

Open another thread or sign out and back in to check history. Filter the displayed rows with **Find in this page** or **Rows with missing values**. Clearing either control leaves the saved result unchanged. The planner understands a limited set of complete sales questions. It does not provide unrestricted chat, new datasets or arbitrary dashboard publishing.

## Create and edit the demonstration chart

Use [the ten-minute private comparison](compose-drafts.md#explore-the-disposable-workspace) in its own window. Run this command once per demonstration.

```sh
.venv/bin/python -B -m scripts.bootstrap.workspace --open
```

Open **Private comparison**, scroll to the fourth answer, choose **Create private dashboard**, then try the year selector and **Edit product chart**. Both years use the original product set. Ranking 2024 again is a different calculation. The approved comparison shows INR 350 and 180, while the fresh 2024 ranking totals INR 270. The temporary dashboard, its authorization and its four starting answers are confined to the demo. Sign-out, tab close or timeout ends the session. The persistent workspace has no dashboard write grant.

## Isolation and support

The persistent project is `kestrel-human`. Only the web service binds to loopback. The warehouse, control, worker and API use private sockets. The launcher will not pull, build, recreate, repair or delete anything. An explicit open or start can start a fully stopped stack in dependency order without rerunning migrations. Use `--check` for a read-only readiness check. A partial, changed or unhealthy stack is held for inspection. Do not point automated QA, load tests, recovery or model operators at this project. Leave the heavy trials idle while testing.

Report the mode, local time and time zone, actions, synthetic example, expected outcome and actual message. Remove personal information and identifiers. For an uncertain write, check history or the saved revision before acting. Do not resubmit to see what happens.
