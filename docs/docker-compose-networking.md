# 从端口到服务发现

每个网关项目有一张 `<项目>_gateway-network` 用户自定义 bridge。宿主访问 `127.0.0.1:<动态端口>`，引擎映射到各自容器的 8000。两个网关各有网络命名空间，可以同时监听 8000。客户端容器内的回环只指向它自己。

[客户端](../integration/compose/client.py)使用 `gateway-native` 或 `gateway-hybrid` 解析地址，再按服务名访问 8000。宿主把解析结果与指定容器网络端点核对。客户端没有发布端口，也不借用宿主网络。桥接网络没有设置 internal，不能据此承诺禁止外连。评测和读取使用 `network_mode: none`，两者不加入桥接网络。

## 重建后怎么判断

运行 `./scripts/docker/compose.sh lifecycle`。工具要求目标容器 ID 改变，重新查找发布端口，并用新客户端复验 DNS 和健康请求。IP 可能复用，旧连接也不能假定可用。双服务实验还核对另一个服务的 ID 和启动时间。具体服务、地址摘要和匹配标志见[网络记录](../experiments/phase-3.5/network-validation.json)。若宿主成功而容器请求失败，先核对项目、网络、服务名和内部端口，避免把动态宿主端口写入客户端。

参考 [Compose 网络](https://docs.docker.com/compose/how-tos/networking/)。
