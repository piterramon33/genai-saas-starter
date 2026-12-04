import { Suspense } from "react";

import { Spinner } from "@/components/ui";

import { ReviewDetail } from "./review-detail";

// `useParams` reads URL data that only exists at request time, so the client component
// renders inside Suspense and the spinner becomes part of the prerendered static shell.
export default function ReviewDetailPage() {
  return (
    <Suspense fallback={<Spinner />}>
      <ReviewDetail />
    </Suspense>
  );
}
