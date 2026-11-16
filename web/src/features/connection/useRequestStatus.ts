import { useCallback, useEffect, useState } from "react";
import type { RequestStatus } from "./requestStatus";
import { onRequestStatusChange, readRequestStatus } from "./requestStatus";

/**
 * Subscribe to the central request-outcome tracker. Components re-render when
 * the most recent completed API request changes status. Credentials are never
 * exposed through this hook.
 */
export function useRequestStatus(): RequestStatus {
  const [status, setStatus] = useState<RequestStatus>(readRequestStatus());
  const handleChange = useCallback(setStatus, []);
  useEffect(() => {
    const unsubscribe = onRequestStatusChange(handleChange);
    return unsubscribe;
  }, [handleChange]);
  return status;
}
