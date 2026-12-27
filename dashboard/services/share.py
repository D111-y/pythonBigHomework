"""手机扫码入口：给当前服务选出一个手机可以访问的局域网地址。"""
import ipaddress
import socket
from urllib.parse import urlsplit


def _is_loopback_host(host):
    name = host.strip().strip("[]").rstrip(".")
    if not name:
        return False
    if name.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(name.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def _is_lan_ipv4(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.version == 4 and not (
        ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast
    )


def lan_ipv4_addresses():
    """按优先级返回本机局域网 IPv4 地址；UDP connect 只选路由，不会发送数据。"""
    found = []

    def add(address):
        if _is_lan_ipv4(address) and address not in found:
            found.append(address)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            add(probe.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass
    return tuple(found)


def _binds_lan(bind_host):
    host = (bind_host or "").strip().strip("[]")
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_unspecified or not ip.is_loopback
    except ValueError:
        return host.lower() not in {"localhost", "localhost.localdomain"}


def _origin(scheme, host, port):
    shown = f"[{host}]" if ":" in host else host
    default_port = 443 if scheme == "https" else 80
    suffix = f":{port}" if port and port != default_port else ""
    return f"{scheme}://{shown}{suffix}/"


def mobile_share(request_host_url, bind_host, bind_port, addresses=None):
    """把请求地址换算成手机可打开的地址；本机地址不能直接生成可用二维码。"""
    parsed = urlsplit(request_host_url)
    scheme = parsed.scheme or "http"
    host = parsed.hostname or "localhost"
    port = parsed.port or bind_port

    if not _is_loopback_host(host):
        return {
            "available": True,
            "status": "ready",
            "url": _origin(scheme, host, port),
            "message": "手机与电脑连接同一 Wi-Fi 后，用相机扫描二维码即可打开大屏。",
        }

    if not _binds_lan(bind_host):
        return {
            "available": False,
            "status": "local_only",
            "url": None,
            "message": "当前服务只监听本机，手机无法访问。请用 --host 0.0.0.0 重启服务后再扫码。",
        }

    candidates = lan_ipv4_addresses() if addresses is None else tuple(addresses)
    if not candidates:
        return {
            "available": False,
            "status": "no_lan_address",
            "url": None,
            "message": "没有找到局域网 IPv4 地址。请确认电脑已连接 Wi-Fi 或网线后重试。",
        }
    return {
        "available": True,
        "status": "ready",
        "url": _origin(scheme, candidates[0], port),
        "message": "手机与电脑连接同一 Wi-Fi 后，用相机扫描二维码即可打开大屏。",
    }
