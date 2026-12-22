import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Terms of Service | VYROX Desktop Publisher",
  description: "Terms for using VYROX Desktop Publisher.",
};

export default function TermsOfServicePage() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <article className="mx-auto max-w-3xl px-6 py-12 leading-8">
        <p className="mb-2 text-sm text-muted-foreground">VYROX Desktop Publisher</p>
        <h1 className="mb-2 text-3xl font-bold">Terms of Service</h1>
        <p className="mb-8 text-sm text-muted-foreground">Last updated: December 22, 2026</p>

        <p className="mb-6">
          These terms apply to your use of VYROX Desktop Publisher, a desktop utility
          that helps you authorize your Google account and manage video uploads to your
          YouTube channel.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Your account and authorization</h2>
        <p className="mb-6">
          You must use a Google account and YouTube channel that you own or are authorized
          to manage. You are responsible for keeping your computer, Google account, and
          local OAuth credentials secure. You may revoke access at any time through your
          Google Account settings.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Your content and publishing choices</h2>
        <p className="mb-6">
          You retain responsibility for all videos, titles, descriptions, thumbnails,
          metadata, and other content you submit. You must have the rights and permissions
          needed to upload that content and must comply with applicable law, YouTube&apos;s
          Terms of Service, Community Guidelines, and copyright policies.
        </p>
        <p className="mb-6">
          Review your content and publishing settings before confirming an upload or
          scheduling action. You are responsible for the visibility, audience, and other
          settings selected for each video.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Acceptable use</h2>
        <p className="mb-6">
          You may not use the application to violate another person&apos;s rights, upload
          unlawful or infringing material, interfere with Google services, or attempt to
          bypass YouTube restrictions or security controls.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Third-party services</h2>
        <p className="mb-6">
          The application connects to Google and YouTube APIs. Your use of those services
          is also governed by Google&apos;s and YouTube&apos;s applicable terms and policies.
          VYROX does not control third-party service availability, decisions, or changes.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Availability and disclaimer</h2>
        <p className="mb-6">
          The application is provided on an as-available basis. No guarantee is made that
          uploads will always succeed or that third-party APIs will remain available or
          unchanged. Keep your own copies of source videos and important metadata.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Limitation of responsibility</h2>
        <p className="mb-6">
          To the extent permitted by applicable law, you are responsible for the content
          you publish and for any consequences arising from your use of the application.
          Nothing in these terms excludes rights or protections that cannot legally be
          excluded.
        </p>

        <h2 className="mb-2 mt-8 text-xl font-semibold">Changes and contact</h2>
        <p className="mb-6">
          These terms may be updated as the application changes. Continued use after an
          update means you accept the revised terms where permitted by law. Questions can
          be sent to{" "}
          <a className="underline underline-offset-4" href="mailto:pay.info.mohamed@gmail.com">
            pay.info.mohamed@gmail.com
          </a>.
        </p>

        <p className="mt-10 border-t border-border pt-5 text-sm text-muted-foreground">
          Related document: <a className="underline" href="/privacy">Privacy Policy</a>
        </p>
      </article>
    </main>
  );
}
