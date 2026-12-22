import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Privacy Policy | VYROX Desktop Publisher",
  description: "Privacy information for VYROX Desktop Publisher.",
};

export default function PrivacyPolicyPage() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <article className="mx-auto max-w-3xl px-6 py-12 leading-8">
        <p className="mb-2 text-sm text-muted-foreground">VYROX Desktop Publisher</p>
        <h1 className="mb-2 text-3xl font-bold">Privacy Policy</h1>
        <p className="mb-8 text-sm text-muted-foreground">Last updated: December 22, 2026</p>

        <p className="mb-6">
          This policy explains how VYROX Desktop Publisher handles information when you
          connect your Google account and use the application to manage videos on your
          YouTube channel.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Information the application uses</h2>
        <ul className="mb-6 list-disc space-y-2 ps-6">
          <li>
            Google account authorization data, including OAuth access and refresh tokens,
            so the application can maintain your authorized connection.
          </li>
          <li>
            Video files and the titles, descriptions, and other publishing details that
            you choose to submit to YouTube.
          </li>
          <li>
            Basic YouTube channel and video information requested for read-only status
            checks, such as channel identity and recent uploads.
          </li>
        </ul>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Where information is stored and sent</h2>
        <p className="mb-4">
          OAuth credentials are stored in the application&apos;s local credentials file
          on the computer where VYROX Desktop Publisher runs. The application uses those
          credentials to communicate directly with Google APIs. Video files and publishing
          details are sent to YouTube only when you initiate an upload or publishing action.
        </p>
        <p className="mb-6">
          VYROX does not operate a separate service that collects your Google password or
          stores copies of your OAuth tokens on its website. Keep your computer and local
          credentials file secure, and do not share that file with anyone.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">How information is used</h2>
        <p className="mb-6">
          Information is used only to authorize the application, perform the YouTube
          actions you request, and display channel or upload status. The application does
          not sell personal information or use Google user data for advertising.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Sharing</h2>
        <p className="mb-6">
          Information required for an upload is transmitted to Google and handled under
          Google&apos;s policies. VYROX does not sell or rent your personal information.
          Do not use the application on a computer you do not trust.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Data retention and deletion</h2>
        <p className="mb-6">
          Authorization files and local logs remain on your computer until you remove
          them. You can revoke the application&apos;s Google access from your Google
          Account security settings. Removing local credentials does not delete videos
          already uploaded to YouTube.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Security</h2>
        <p className="mb-6">
          Access tokens are refreshed through Google&apos;s OAuth process. You are
          responsible for protecting access to the computer and files where the
          application stores its credentials.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Children</h2>
        <p className="mb-6">
          VYROX Desktop Publisher is not designed for children under 13 and is not
          knowingly directed to them.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Changes and contact</h2>
        <p className="mb-6">
          This policy may be updated when the application&apos;s functionality or data
          handling changes. For privacy questions, contact{" "}
          <a className="underline underline-offset-4" href="mailto:pay.info.mohamed@gmail.com">
            pay.info.mohamed@gmail.com
          </a>.
        </p>

        <p className="mt-10 border-t border-border pt-5 text-sm text-muted-foreground">
          Related document: <a className="underline" href="/terms">Terms of Service</a>
        </p>
      </article>
    </main>
  );
}
