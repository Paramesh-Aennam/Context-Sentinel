"""NetworkX entity graph engine with benign super-node filtering (degree > 15)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import networkx as nx


def mask_person_name(name: str) -> str:
    """Mask personal name into initial-plus-asterisks format (e.g., 'A*** R***')."""
    parts = [p.strip() for p in name.split() if p.strip()]
    if not parts:
        return "***"
    return " ".join(f"{part[0]}***" for part in parts)


def _ensure_dt(val: datetime | str) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(val)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_graph_features_and_subgraphs(
    customers_by_id: dict[str, dict[str, Any]],
    accounts_by_cust: dict[str, dict[str, Any]],
    devices_by_id: dict[str, dict[str, Any]],
    ips_by_id: dict[str, dict[str, Any]],
    counterparties_by_id: dict[str, dict[str, Any]],
    flagged_entities: list[dict[str, Any]],
    events: list[dict[str, Any]],
    cutoff_time: datetime | None = None,
    super_node_degree_limit: int = 15,
) -> dict[str, dict[str, Any]]:
    """Build point-in-time NetworkX entity graph, prune super-nodes, and extract per-case metrics."""
    raw_graph = nx.Graph()

    flagged_map: dict[str, dict[str, Any]] = {}
    for flg in flagged_entities:
        flagged_map[flg["entity_id"]] = flg

    # Register customer and account backbone
    for cid, cust in customers_by_id.items():
        acct = accounts_by_cust[cid]
        aid = acct["account_id"]
        raw_graph.add_node(
            cid,
            node_type="customer",
            label=f"{cid} ({mask_person_name(cust['full_name'])})",
            is_flagged=cid in flagged_map,
        )
        raw_graph.add_node(
            aid,
            node_type="account",
            label=acct["account_number_masked"],
            customer_id=cid,
            is_flagged=aid in flagged_map,
        )
        raw_graph.add_edge(cid, aid, relation="owns_account", weight=1.0)

    # Accumulate entity edges strictly up to cutoff_time
    cutoff_dt = _ensure_dt(cutoff_time) if cutoff_time is not None else None
    edge_counts: dict[tuple[str, str, str], dict[str, Any]] = {}

    for evt in events:
        evt_dt = _ensure_dt(evt["event_time"])
        if cutoff_dt is not None and evt_dt > cutoff_dt:
            continue
        cid = evt["customer_id"]
        if cid not in accounts_by_cust:
            continue
        aid = accounts_by_cust[cid]["account_id"]
        amt = float(evt.get("amount", 0.0) or 0.0)

        dev_id = evt.get("device_id")
        if dev_id and dev_id in devices_by_id:
            dev = devices_by_id[dev_id]
            raw_graph.add_node(
                dev_id,
                node_type="device",
                label=f"{dev_id} ({dev.get('os_type', 'Device')})",
                is_flagged=dev_id in flagged_map,
                is_emulator=bool(dev.get("is_emulator")),
            )
            key = (aid, dev_id, "used_device")
            rec = edge_counts.setdefault(key, {"count": 0, "volume": 0.0})
            rec["count"] += 1

        ip_id = evt.get("ip_id")
        if ip_id and ip_id in ips_by_id:
            ip = ips_by_id[ip_id]
            raw_graph.add_node(
                ip_id,
                node_type="ip",
                label=f"{ip_id} ({ip.get('country_code', 'IN')}{' VPN' if ip.get('is_vpn') else ''})",
                is_flagged=ip_id in flagged_map,
                is_vpn=bool(ip.get("is_vpn")),
            )
            key = (aid, ip_id, "used_ip")
            rec = edge_counts.setdefault(key, {"count": 0, "volume": 0.0})
            rec["count"] += 1

        cp_id = evt.get("counterparty_id")
        if cp_id and cp_id in counterparties_by_id:
            cp = counterparties_by_id[cp_id]
            raw_graph.add_node(
                cp_id,
                node_type="counterparty",
                label=f"{cp['name']} ({cp.get('country_code', 'IN')})",
                is_flagged=cp_id in flagged_map,
                counterparty_type=cp.get("counterparty_type", "merchant"),
            )
            key = (aid, cp_id, "transacted_with")
            rec = edge_counts.setdefault(key, {"count": 0, "volume": 0.0})
            rec["count"] += 1
            rec["volume"] += amt

    for (src, dst, rel), rec in edge_counts.items():
        raw_graph.add_edge(src, dst, relation=rel, weight=float(rec["count"]), volume=round(rec["volume"], 2))

    # Identify and prune benign super-nodes (device, ip, counterparty with degree > limit)
    super_nodes: dict[str, dict[str, Any]] = {}
    for node_id, attrs in raw_graph.nodes(data=True):
        ntype = attrs.get("node_type")
        if ntype in {"device", "ip", "counterparty"}:
            deg = raw_graph.degree(node_id)
            if deg > super_node_degree_limit:
                super_nodes[node_id] = {
                    "id": node_id,
                    "node_type": ntype,
                    "label": attrs.get("label", node_id),
                    "raw_degree": int(deg),
                    "reason": f"Filtered benign hub (degree {deg} > {super_node_degree_limit})",
                }

    filtered_graph = raw_graph.copy()
    filtered_graph.remove_nodes_from(super_nodes.keys())

    flagged_nodes_in_graph = [
        n for n, attrs in filtered_graph.nodes(data=True) if attrs.get("is_flagged")
    ]

    results: dict[str, dict[str, Any]] = {}

    for cid in customers_by_id:
        aid = accounts_by_cust[cid]["account_id"]

        # Super-nodes connected to this customer's account in the raw graph
        cust_filtered_super_nodes = [
            super_nodes[nbr]
            for nbr in raw_graph.neighbors(aid)
            if nbr in super_nodes
        ]

        # Connected component metrics in filtered graph
        component_nodes = nx.node_connected_component(filtered_graph, aid)
        component_size = len(component_nodes)
        component_customer_count = sum(
            1 for n in component_nodes if filtered_graph.nodes[n].get("node_type") == "customer"
        )

        # Shared device/IP/counterparty counts across accounts (post super-node filtering)
        shared_dev_max = 1
        shared_ip_max = 1
        shared_cp_max = 1
        entity_neighbors = list(filtered_graph.neighbors(aid))
        graph_node_degree = sum(
            1
            for nbr in entity_neighbors
            if filtered_graph.nodes[nbr].get("node_type") in {"device", "ip", "counterparty"}
        )

        for nbr in entity_neighbors:
            ntype = filtered_graph.nodes[nbr].get("node_type")
            acct_neighbors = sum(
                1 for nn in filtered_graph.neighbors(nbr) if filtered_graph.nodes[nn].get("node_type") == "account"
            )
            if ntype == "device":
                shared_dev_max = max(shared_dev_max, acct_neighbors)
            elif ntype == "ip":
                shared_ip_max = max(shared_ip_max, acct_neighbors)
            elif ntype == "counterparty":
                shared_cp_max = max(shared_cp_max, acct_neighbors)

        # Shortest-path distance from customer's account to any flagged entity in filtered graph
        min_hops = 99
        flagged_within_3 = 0
        for flg_node in flagged_nodes_in_graph:
            if flg_node in component_nodes:
                dist = int(nx.shortest_path_length(filtered_graph, source=aid, target=flg_node))
                if dist < min_hops:
                    min_hops = dist
                if dist <= 3:
                    flagged_within_3 += 1

        flagged_proximity = round(1.0 / min_hops, 4) if min_hops <= 4 else 0.0

        # Build bounded ego-network subgraph JSON (radius 3 from customer node on filtered graph)
        ego_nodes = {cid, aid}
        # Always include direct entity neighbors of aid + 2-hop peer accounts/customers + flagged nodes within 3 hops
        lengths = nx.single_source_shortest_path_length(filtered_graph, aid, cutoff=3)
        ordered_ego = sorted(
            lengths.items(),
            key=lambda kv: (
                0 if filtered_graph.nodes[kv[0]].get("is_flagged") else 1,
                kv[1],
                kv[0],
            ),
        )
        for node_id, _dist in ordered_ego[:35]:
            ego_nodes.add(node_id)
            if filtered_graph.nodes[node_id].get("node_type") == "account":
                peer_cid = filtered_graph.nodes[node_id].get("customer_id")
                if peer_cid:
                    ego_nodes.add(peer_cid)

        sub = filtered_graph.subgraph(ego_nodes)
        nodes_json = []
        for n_id, attrs in sub.nodes(data=True):
            nodes_json.append(
                {
                    "id": n_id,
                    "node_type": attrs.get("node_type", "unknown"),
                    "label": attrs.get("label", n_id),
                    "is_flagged": bool(attrs.get("is_flagged", False)),
                    "is_target": n_id in {cid, aid},
                    "degree": int(filtered_graph.degree(n_id)),
                    "metadata": {
                        k: v
                        for k, v in attrs.items()
                        if k not in {"node_type", "label", "is_flagged"}
                    },
                }
            )

        edges_json = []
        for src, dst, e_attrs in sub.edges(data=True):
            edges_json.append(
                {
                    "source": src,
                    "target": dst,
                    "relation": e_attrs.get("relation", "linked"),
                    "weight": float(e_attrs.get("weight", 1.0)),
                    "metadata": {"volume": float(e_attrs.get("volume", 0.0))},
                }
            )

        pattern_tags: list[str] = []
        if shared_dev_max >= 2:
            pattern_tags.append("shared_device_ring")
        if shared_ip_max >= 2:
            pattern_tags.append("shared_ip_cluster")
        if min_hops <= 3:
            pattern_tags.append("flagged_entity_link")

        results[cid] = {
            "features": {
                "graph_node_degree": int(graph_node_degree),
                "connected_component_size": int(component_size),
                "connected_component_customer_count": int(component_customer_count),
                "shared_device_account_count": int(shared_dev_max),
                "shared_ip_account_count": int(shared_ip_max),
                "shared_counterparty_account_count": int(shared_cp_max),
                "hops_to_flagged": int(min_hops),
                "flagged_proximity_score": flagged_proximity,
                "flagged_neighbor_count": int(flagged_within_3),
                "filtered_super_node_count": int(len(cust_filtered_super_nodes)),
            },
            "pattern_tags": pattern_tags,
            "subgraph_json": {
                "nodes": sorted(nodes_json, key=lambda n: (0 if n["is_target"] else 1, n["node_type"], n["id"])),
                "edges": edges_json,
                "filtered_super_nodes": cust_filtered_super_nodes,
            },
        }

    return results
