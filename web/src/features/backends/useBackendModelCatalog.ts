import { useQuery } from "@tanstack/react-query";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { orderCatalog } from "../../lib/catalogOrdering";
import type { ConnectionInfo } from "../connection/Connection";

type Backend = components["schemas"]["Backend"];
type Api = ReturnType<typeof createApi>;

export function useBackendModelCatalog(
  api: Api,
  connection: ConnectionInfo,
  backend: Backend | undefined,
) {
  const info = useQuery({
    queryKey: ["info", connection.baseUrl, connection.token],
    queryFn: async () => {
      const result = await api.GET("/info");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
  });
  const supported =
    backend?.supports_model_catalog === true &&
    info.data?.capabilities?.includes("backend-model-catalog") === true;
  const catalog = useQuery({
    queryKey: [
      "backend-model-catalog",
      connection.baseUrl,
      connection.token,
      backend?.id,
    ],
    enabled: supported,
    queryFn: async () => {
      if (!backend) throw new Error("Backend is not selected");
      const result = await api.GET("/backends/{backend_id}/models", {
        params: { path: { backend_id: backend.id } },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return orderCatalog(result.data.models).map((model) => model.id);
    },
  });
  return { supported, catalog };
}
