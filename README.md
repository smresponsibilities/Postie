# Postie

A no-login HTTP workbench that runs entirely in your browser. Send a one-off request, or keep a set of named request templates and run them against different environments.

[Live app](https://shivammahajan.com/postie/) · [Case study](https://shivammahajan.com/projects/postie/) · [MIT license](LICENSE)

## Try one local request

From the repository root, start a local server and leave it running.

```sh
python -m http.server 8000 --bind 127.0.0.1
```

1. Open [Postie](http://127.0.0.1:8000/) and select **Load sample GET**. This fills the endpoint and does not send a request.
2. Choose **Send request**. Look for **200** and `mint-oolong-local-demo` in the JSON response.
3. Change `tea.json` to `missing-tea.json` and send again. You should see **404**.
4. Restore `tea.json` and resend. You should see **200** and the same blend again.

## Try a collection

Serve this directory with `python -m http.server 8000` and open `http://localhost:8000`. No install, build, proxy, analytics, or backend is required.

1. In **Environment & session variables**, name an environment and enter the base URL of an API you control. Save it. Environments are local to this browser origin.
2. Enter an endpoint such as `{{baseUrl}}/items`. Add repeatable query rows, headers, and optionally a JSON or plain-text body. Use placeholders like `Bearer {{token}}` in headers or `{"name":"{{item}}"}` in JSON. Values inside endpoint paths and query strings are encoded as data: a slash in an item name stays in that one segment, and an ampersand in a search term stays in that one value. Use a literal host or the selected `{{baseUrl}}`. Values in JSON strings are escaped as data, not interpolated as JSON syntax. GET and HEAD skip the body; switching back restores your text until you leave the editor.
3. Enter the variable values in the environment panel. **Send request** is the only action that dispatches a request. Read status, body, headers, elapsed time and response body bytes (preview capped at 2 MiB). The response identifies the sent method and origin, and flags when you have edited the request since sending. JSON formatting preserves exact numeric IDs, duplicate keys and escape spelling. Switch to the original decoded response text or copy it explicitly; truncated previews cannot be copied as a complete response. Cancel stops waiting locally; it cannot undo work on the destination server.
4. Set a collection and a request name and choose **Save request**. Find and reopen it from the library; edit or rename it, or start a new request. Choose another environment to reuse the same template. Opening an entry never sends it.
5. Export a versioned JSON collection to back up templates. Import validates the entire file (1 MiB / 200 requests), skips identical entries and rejects conflicting names before changing anything. Imports never run requests. Back up before clearing browser data.

Choose **Reset form** beside **Send request** to start with an empty GET request. Confirming also discards any recoverable draft from an older version. Saved requests, environments and History stay intact.

## Bring a request from the command line

Open **Paste a cURL request**, paste one Bash-style command and choose **Open in editor**. Nothing is executed, saved or sent. Inspect the method, endpoint, query rows, headers and body, then use **Send request**. If you already have unsaved edits, declining the discard prompt keeps them intact.

For example, use this against your own local API:

```sh
curl 'http://localhost:8000/items?tag=tea&tag=mint' \
  --json '{ "quantity": 2 }'
```

- Supports a literal HTTP(S) URL, `--url`, `-X/--request`, `-H/--header`, and a single literal JSON or form body (`-d`, `--data`, `--data-raw`, `--data-binary`, or `--json`). JSON is shown as plain text to preserve whitespace and large integers. Repeated query keys become rows; unusual encodings remain in Endpoint to avoid rewriting their bytes.
- Literal authorization and recognized sensitive header/query values are discarded and replaced by named session variables. Select a trusted environment and fill them yourself. Declared JSON/form credential fields are rejected. Unknown fields can still contain private data: review the template before saving.
- Quote URLs with query strings. Shell substitutions, multiple commands or URLs, files, cookies, multipart forms, redirect/transport flags, and browser-controlled headers are not imported. An error leaves the existing editor alone. **Discard paste** forgets the pasted command.

## Send a multipart form

On POST, PUT, PATCH, or another method that accepts a body, select **Multipart form**.
Enter text fields as one `name=value` per line (repeat a name to send multiple
values), and optionally choose up to four files totaling 8 MiB. The file field
name defaults to `file`. Text is literal, not a template. Leave Content-Type
unset so the browser can include its multipart boundary. Review the destination
and press **Send request**.

Multipart drafts cannot be saved to collections or replayed from History.
Opening another request or leaving the page clears the draft's fields and file
selections. A failed send leaves the draft available for an explicit retry.
The browser's normal CORS restrictions still apply.

## Where data goes

- Templates and environment names/base URLs are stored explicitly in browser local storage. Unrelated tabs and origins do not share secret values. Unsaved editor changes are not auto-persisted. The app offers to recover a draft written by older versions.
- Variable values exist only in this page's memory, per environment; refreshing or leaving clears them. Exports do not contain environment values. Only send requests that use variables to the same origin (scheme, host and port) as the selected environment. Variable-bearing requests require HTTPS except on loopback. Redirects are not followed and ambient cookies are omitted.
- **Review the entire template before saving or sharing.** Built-in checks reject embedded URL credentials and common literal credential fields; they cannot recognize every sensitive value, especially free text. Template names, literal URLs, headers, query rows and bodies are included in backups.
- New History entries store origin, method, status, elapsed time and optionally a reference to a named request, **not** full URLs, headers, bodies or response contents. Reopening a reference loads the current saved template, not a historical snapshot. Existing history is readable and removable without silently deleting past data.
- Browser networking rules still apply, including CORS, mixed-content restrictions and forbidden request headers. Some response headers are not exposed by the browser. Postie does not route requests through a remote service.
- No request scripts or executable imports. JSON and text are displayed as text. All counts and timings describe this browser's response, not network transfer size.

## Development

The shipped files are plain HTML, CSS and JavaScript. No compilation step or runtime packages.

```sh
node --test tests/*.test.cjs
# Selenium plus matching browser drivers; fixtures bind to loopback:
python -m pip install selenium
FIREFOX_BIN=/path/to/firefox GECKODRIVER=/path/to/geckodriver python tests/browser_flow.py
POSTIE_BROWSER=chrome CHROME_BIN=/path/to/chrome CHROMEDRIVER=/path/to/chromedriver python tests/browser_flow.py
```
