# Changing your app with Claude

For the teacher or staff member who owns an app. You don't need to know how
to code or anything about Google Cloud.

## Opening your app

Your app has a web address, ending in `.run.app`. IT gets it at the end of
setup; ask them for it if you don't have it, and bookmark it. Anyone allowed
in opens it in a browser and signs in with their school Google account.
There's nothing to install.

If someone says they can't get in, there are two possible reasons. If they
see a Google page saying they don't have access, they (or their group)
aren't on the app's access list: IT adds them. If they reach the app but
it says they don't have access, they have no role inside it: that's
`roles.yaml`, which Claude can change by pull request.

## How a change happens

1. **Ask Claude.** Open Claude with this repo connected and describe what
   you want in plain words: "Add a due date to each announcement" or "Only
   let the counselors see the notes page."
2. **Claude opens a pull request.** That's a proposed change on GitHub. The
   live app isn't touched yet.
3. **Try the preview.** A preview copy of the app with your change appears
   in a few minutes, and its link is posted on the pull request. It has its
   own separate data, so try anything.
4. **Ask for changes** if it isn't right; Claude updates the same pull
   request and the preview updates too.
5. **Merge** when you're happy. The live app updates a few minutes later.

## What needs IT

Some files decide who can sign in, what each role can do, and how the app
is deployed. Changes to those need your IT person's approval before they
can be merged, even if Claude makes them:

- who can open the app, and its roles (`app.yaml`, `roles.yaml`)
- the sign-in library, deploy files and setup script
- the instructions Claude follows (`CLAUDE.md`)

Claude will tell you when a change touches these.

## Things to ask IT about first

- Storing anything about students: grades, notes, accommodations, contact
  details. The app has to be marked as holding student data and reviewed.
- Connecting to another system (Canvas, your SIS, email). It usually needs a
  secret that only IT can set.

## Trying it on your own computer

Not needed, but possible: open the repo in GitHub Codespaces (Code →
Codespaces). It runs with a pretend sign-in and data that's forgotten when
it stops.
