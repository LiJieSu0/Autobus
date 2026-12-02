"""從 AALC 匯入範本素材（只讀 AALC clone，不執行其程式）。

用法：uv run python tools/import_aalc_assets.py <aalc_repo_path> [--dry-run]

- 來源：<aalc>/assets/images/default/{share,en}（2560x1440 基準）
- 縮放：x0.75（INTER_AREA）到 1920x1080 基準
- 「黑幕」圖（整張 2560x1440，只留元件）裁成元件 bbox，bbox 換算成建議搜尋 ROI
- 輸出：resources/templates/{shared,en}/<category>/<name>.png ＋ manifest.json
- 2560x1440 黑幕全螢幕圖另存縮放版到 tests/fixtures/screens/aalc/（離線場景回歸用）

素材授權見 NOTICE.md（AALC，AGPL-3.0）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

from limbus_auto.imaging.imageio import read_image, write_image

SCALE = 0.75
ROI_PAD = 45  # 1920 基準像素；黑幕 bbox 外擴量
MASK_LEVEL = 12  # 灰階 <= 此值視為黑幕
DEFAULT_THRESHOLD = 0.8
ROOT = Path(__file__).resolve().parent.parent

# (來源相對路徑（default/ 之下，省略 .png）, 邏輯 ID "<category>.<name>", 單獨出現時預期場景（空=不做 fixture）[, 門檻])
# 場景名稱需與 resources/ui_layouts/scenes.toml 一致。
ASSETS: list[tuple] = [
    # loading
    ("share/base/connecting_assets", "loading.connecting", "loading"),
    ("share/base/waiting_assets", "loading.waiting", "loading"),
    ("share/base/waiting_2_assets", "loading.waiting_2", "loading"),
    # lobby（大廳）
    ("share/home/drive_assets", "lobby.drive", "lobby"),
    ("share/home/window_assets", "lobby.window", "lobby"),
    ("share/home/enkephalin_box_assets", "lobby.enkephalin_box", "lobby"),
    ("share/home/inferno_bus_assets", "lobby.inferno_bus", "lobby"),
    ("share/home/mail_assets", "lobby.mail", ""),
    # md_entry（Drive 選單／鏡牢入口）
    ("en/home/mirror_dungeons_assets", "md_entry.mirror_dungeons", "md_entry"),
    ("en/home/luxcavation_assets", "md_entry.luxcavation", ""),
    ("share/mirror/road_to_mir/enter_mirror_assets", "md_entry.enter_mirror", "md_entry"),
    ("share/mirror/road_to_mir/infinity_mirror_enter_assets", "md_entry.infinity_enter", ""),
    ("share/mirror/road_to_mir/level_confirm_assets", "md_entry.level_confirm", ""),
    ("en/mirror/road_to_mir/enter_assets", "md_entry.enter", "md_entry"),
    ("en/mirror/road_to_mir/resume_assets", "md_entry.resume", "md_entry"),
    ("share/mirror/infinity_mirror_assets", "md_entry.infinity_mirror", ""),
    # starlight（夢星加成）
    ("share/mirror/road_to_mir/dreaming_star/dreaming_star_enter_assets", "starlight.enter", "starlight"),
    ("share/mirror/road_to_mir/dreaming_star/coins_assets", "starlight.coins", "starlight"),
    ("share/mirror/road_to_mir/dreaming_star/select_star_confirm_assets", "starlight.confirm", "starlight"),
    ("share/mirror/road_to_mir/dreaming_star/level_one_bonus_assets", "starlight.level_one_bonus", ""),
    ("share/mirror/road_to_mir/dreaming_star/level_two_bonus_assets", "starlight.level_two_bonus", ""),
    ("share/mirror/road_to_mir/dreaming_star/convert_star_to_cost_assets", "starlight.convert_to_cost", ""),
    ("share/mirror/road_to_mir/dreaming_star/no_convert_star_to_cost_assets", "starlight.no_convert", ""),
    # team（選隊／編隊）
    ("share/mirror/road_to_mir/select_team_stars_assets", "team.select_stars", "team_select"),
    ("en/mirror/road_to_mir/select_team_confirm_assets", "team.select_confirm", "team_select"),
    ("share/teams/identify_assets", "team.identify", "team_select"),
    ("share/teams/none_sinner_assets", "team.none_sinner", ""),
    ("share/teams/team_code_assets", "team.team_code", ""),
    ("share/teams/clear_selection_confirm_assets", "team.clear_selection_confirm", ""),
    ("en/battle/normal_to_battle_assets", "team.to_battle", "team_select"),
    ("en/battle/chaim_to_battle_assets", "team.to_battle_claim", ""),
    ("en/battle/select_none_assets", "team.unselected_popup", ""),
    # init_gift（開局 EGO 飾品）
    ("en/mirror/road_to_mir/select_init_ego_gifts_confirm_assets", "init_gift.confirm", "init_gift"),
    ("en/mirror/road_to_mir/burn_gift_assets", "init_gift.burn", "init_gift"),
    ("en/mirror/road_to_mir/bleed_gift_assets", "init_gift.bleed", "init_gift"),
    ("en/mirror/road_to_mir/tremor_gift_assets", "init_gift.tremor", "init_gift"),
    ("en/mirror/road_to_mir/rupture_gift_assets", "init_gift.rupture", "init_gift"),
    ("en/mirror/road_to_mir/sinking_gift_assets", "init_gift.sinking", "init_gift"),
    ("en/mirror/road_to_mir/poise_gift_assets", "init_gift.poise", "init_gift"),
    ("en/mirror/road_to_mir/charge_gift_assets", "init_gift.charge", "init_gift"),
    ("en/mirror/road_to_mir/slash_gift_assets", "init_gift.slash", "init_gift"),
    ("en/mirror/road_to_mir/pierce_gift_assets", "init_gift.pierce", "init_gift"),
    ("en/mirror/road_to_mir/blunt_gift_assets", "init_gift.blunt", "init_gift"),
    ("share/mirror/road_to_mir/activate_gift_search_off_assets", "init_gift.search_off", ""),
    ("share/mirror/road_to_mir/activate_gift_search_on_assets", "init_gift.search_on", ""),
    # theme_pack（主題包）
    ("share/mirror/theme_pack/feature_theme_pack_assets", "theme_pack.feature", "theme_pack"),
    ("share/mirror/theme_pack/theme_pack_setting_assets", "theme_pack.setting", "theme_pack"),
    ("share/mirror/theme_pack/refresh_assets", "theme_pack.refresh", ""),
    ("share/mirror/theme_pack/normal_assets", "theme_pack.normal", ""),
    ("share/mirror/theme_pack/hard_assets", "theme_pack.hard", ""),
    ("share/mirror/theme_pack/theme_pack_features", "theme_pack.card_marker", ""),
    # map（鏡牢路線圖）
    ("share/mirror/road_in_mir/legend_assets", "map.legend", "map"),
    ("share/mirror/road_in_mir/get_floor_bbox", "map.floor_title", "map"),
    ("share/mirror/road_in_mir/enter_assets", "map.enter", ""),
    ("share/mirror/mybus_default_distance", "map.bus_default", ""),
    ("share/mirror/mybus_maximum_distance", "map.bus_maximum", ""),
    ("share/mirror/road_in_mir/battle", "map.node_battle", ""),
    ("share/mirror/road_in_mir/event", "map.node_event", ""),
    ("share/mirror/road_in_mir/shop", "map.node_shop", ""),
    ("share/mirror/road_in_mir/risky_encounter", "map.node_risky", ""),
    ("share/mirror/road_in_mir/focused_encounter", "map.node_focused", ""),
    ("share/mirror/road_in_mir/clear_floor", "map.clear_floor", ""),
    ("share/mirror/road_in_mir/not_passed_floor", "map.not_passed_floor", ""),
    ("share/mirror/road_in_mir/event_effect_button", "map.event_effect_button", ""),
    ("share/mirror/road_in_mir/select_event_effect_confirm", "map.event_effect_confirm", ""),
    # battle（戰鬥）
    ("share/battle/win_rate_assets", "battle.win_rate", "battle_select"),
    ("share/battle/win_rate_card", "battle.win_rate_card", "", 0.75),
    ("share/battle/gear_right", "battle.gear_right", "", 0.9),
    ("share/battle/gear_left", "battle.gear_left", "", 0.9),
    ("share/battle/more_information_assets", "battle.more_information", "battle_select"),
    ("share/battle/turn_assets", "battle.turn", "battle_select"),
    ("share/battle/turn_ocr_assets", "battle.turn_ocr", ""),
    ("share/battle/view_status_assets", "battle.view_status", ""),
    ("share/battle/in_mirror_assets", "battle.in_mirror", ""),
    ("share/battle/skill_table_left", "battle.skill_table_left", ""),
    ("share/battle/skill_table_right", "battle.skill_table_right", ""),
    ("share/battle/pause_assets", "battle.pause", "battle_active"),
    ("share/battle/setting_assets", "battle.setting", ""),
    ("share/battle/give_up_assets", "battle.give_up", ""),
    ("share/battle/normal_give_up_assets", "battle.give_up_confirm", ""),
    ("share/battle/battle_finish_confirm_assets", "battle.finish_confirm", "battle_result"),
    ("share/battle/continue_assets", "battle.continue", ""),
    # defeat（戰敗）
    ("share/battle/dead_all", "defeat.dead_all", "defeat"),
    ("share/battle/dead_all_confirm_assets", "defeat.dead_all_confirm", "defeat"),
    ("en/battle/dead", "defeat.dead_label", ""),
    # event（事件）
    ("en/event/choices_assets", "event.choices", "event"),
    ("en/event/commence_assets", "event.commence", "event"),
    ("en/event/commence_battle_assets", "event.commence_battle", "event"),
    ("en/event/continue_assets", "event.continue", "event"),
    ("en/event/proceed_assets", "event.proceed", "event"),
    ("share/event/skip_assets", "event.skip", "event"),
    ("share/event/select_first_option_assets", "event.select_first_option", ""),
    ("share/event/perform_the_check_feature_assets", "event.check_feature", "event"),
    ("en/event/advantage_check", "event.advantage_check", ""),
    ("en/event/very_high", "event.rate_very_high", ""),
    ("en/event/high", "event.rate_high", ""),
    ("en/event/normal", "event.rate_normal", ""),
    ("en/event/low", "event.rate_low", ""),
    ("en/event/very_low", "event.rate_very_low", ""),
    ("en/event/gain_a_ego_depending_on_result", "event.gain_ego_by_result", ""),
    ("en/event/select_to_gain_ego", "event.select_to_gain_ego", ""),
    ("share/event/unknown_event", "event.unknown_event", ""),
    # shop / rest（商店、休息）
    ("share/mirror/shop/shop_coins_assets", "shop.coins", "shop"),
    ("en/mirror/shop/leave_assets", "shop.leave", "shop"),
    ("en/mirror/shop/purchase_assets", "shop.purchase", "shop"),
    ("en/mirror/shop/power_up_assets", "shop.power_up", "shop"),
    ("en/mirror/shop/fuse_ego_gift_assets", "shop.fuse", "shop"),
    ("share/mirror/shop/refresh_assets", "shop.refresh", "shop"),
    ("share/mirror/shop/refresh_keyword_assets", "shop.refresh_keyword", ""),
    ("share/mirror/shop/sell_gift_assets", "shop.sell", ""),
    ("share/mirror/shop/sort_button_assets", "shop.sort", ""),
    ("share/mirror/shop/leave_shop_confirm_assets", "shop.leave_confirm", ""),
    ("share/mirror/shop/my_money_bbox", "shop.my_money", ""),
    ("share/mirror/shop/enhance_gifts_assets", "shop.enhance_gifts", ""),
    ("share/mirror/shop/fuse_gift_assets", "shop.fuse_gift", ""),
    ("share/mirror/shop/heal_sinner/heal_sinner_assets", "rest.heal_sinner", "rest"),
    ("share/mirror/shop/heal_sinner/heal_all_sinner_assets", "rest.heal_all", "rest"),
    ("en/mirror/shop/heal_sinner/heal_sinner_return_assets", "rest.return", "rest"),
    # reward（獎勵卡、飾品獲得）
    ("en/mirror/road_in_mir/select_encounter_reward_card_assets", "reward.select_card", "reward_card"),
    ("share/mirror/get_reward_card/continue_choosing_assets", "reward.continue_choosing", ""),
    ("share/mirror/get_reward_card/get_reward_card_confirm_assets", "reward.card_confirm", ""),
    ("share/mirror/get_reward_card/gain_cost", "reward.gain_cost", ""),
    ("share/mirror/get_reward_card/gain_ego", "reward.gain_ego", ""),
    ("share/mirror/get_reward_card/gain_starlight", "reward.gain_starlight", ""),
    ("en/mirror/road_in_mir/acquire_ego_gift_select_assets", "gift.acquire_select", "gift_get"),
    ("en/mirror/road_in_mir/refuse_gift_assets", "gift.refuse", "gift_get"),
    ("share/mirror/road_in_mir/acquire_ego_gift_box_assets", "gift.box", "gift_get"),
    ("share/mirror/road_in_mir/acquire_ego_gift_refuse_assets", "gift.refuse_button", ""),
    ("share/mirror/road_in_mir/ego_gift_get_confirm_assets", "gift.get_confirm", "gift_get"),
    ("share/mirror/road_in_mir/ego_gift_get_bbox", "gift.get_title", "gift_get"),
    ("share/mirror/road_in_mir/refuse_gift_confirm_assets", "gift.refuse_confirm", ""),
    # settlement（結算）
    ("share/mirror/claim_reward/battle_statistics_assets", "settle.battle_statistics", "settlement"),
    ("share/mirror/claim_reward/claim_rewards_assets", "settle.claim_rewards", "settlement"),
    ("share/mirror/claim_reward/claim_rewards_confirm_assets", "settle.claim_confirm", "settlement"),
    ("share/mirror/claim_reward/complete_mirror_100%_assets", "settle.complete_100", "settlement"),
    ("share/mirror/claim_reward/rewards_acquired_assets", "settle.rewards_acquired", "settlement"),
    ("share/mirror/claim_reward/clear_assets", "settle.clear", ""),
    ("en/mirror/claim_reward/use_enkephalin_assets", "settle.use_enkephalin", "settlement"),
    ("en/mirror/claim_reward/claim_forfeit_assets", "settle.claim_forfeit", "settlement"),
    # mirror_menu（鏡牢內設定選單）
    ("share/mirror/road_in_mir/setting_assets", "mirror_menu.setting", ""),
    ("share/mirror/road_in_mir/to_window_assets", "mirror_menu.to_window", "mirror_menu"),
    ("share/mirror/road_in_mir/forfeit_assets", "mirror_menu.forfeit", "mirror_menu"),
    ("share/mirror/road_in_mir/towindow&forfeit_confirm_assets", "mirror_menu.confirm", "mirror_menu"),
    # popup（通用彈窗）
    ("en/base/notification_close_assets", "popup.notification_close", "popup"),
    ("en/base/try_again", "popup.try_again", "popup"),
    ("en/base/retry", "popup.retry", "popup"),
    ("en/base/retry_countdown", "popup.retry_countdown", "popup"),
    ("share/base/renew_confirm_assets", "popup.renew_confirm", "popup"),
    ("share/base/update_confirm_assets", "popup.update_confirm", "popup"),
    ("share/base/update_close_assets", "popup.update_close", "popup"),
    ("share/base/only_option_assets", "popup.only_option", "popup"),
    ("share/base/leave_up_assets", "popup.leave_up", ""),
    ("share/base/leave_up_confirm_assets", "popup.leave_up_confirm", ""),
    ("share/enkephalin/enkephalin_confirm_assets", "popup.enkephalin_confirm", "popup"),
    ("share/enkephalin/enkephalin_cancel_assets", "popup.enkephalin_cancel", "popup"),
    ("en/enkephalin/use_lunacy_assets", "popup.use_lunacy", "popup"),
]


def find_mask_bbox(img: np.ndarray) -> tuple[int, int, int, int] | None:
    """黑幕圖（2560x1440、大面積全黑）回傳非黑 bbox (x,y,w,h)；否則 None。"""
    h, w = img.shape[:2]
    if w < 2000:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    lit = gray > MASK_LEVEL
    if not lit.any() or lit.mean() > 0.5:  # 全黑或真全螢幕截圖，不是黑幕
        return None
    ys, xs = np.where(lit)
    return int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)


def scale_image(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    size = (max(1, round(w * SCALE)), max(1, round(h * SCALE)))
    return cv2.resize(img, size, interpolation=cv2.INTER_AREA)


def suggest_roi(bbox: tuple[int, int, int, int] | None) -> list[int]:
    """黑幕 bbox（2560 座標）→ 1920 基準 ROI（外擴 ROI_PAD，夾限）；無 bbox 則整屏。"""
    if bbox is None:
        return [0, 0, 1920, 1080]
    x, y, w, h = (v * SCALE for v in bbox)
    x0 = max(0, int(x - ROI_PAD))
    y0 = max(0, int(y - ROI_PAD))
    x1 = min(1920, int(x + w + ROI_PAD) + 1)
    y1 = min(1080, int(y + h + ROI_PAD) + 1)
    return [x0, y0, x1 - x0, y1 - y0]


def import_asset(img: np.ndarray) -> tuple[np.ndarray, list[int], list[int], bool]:
    """回傳 (縮放後範本, ROI, 原始元件尺寸 [w,h], 是否黑幕圖)。"""
    bbox = find_mask_bbox(img)
    if bbox is None:
        return scale_image(img), suggest_roi(None), [img.shape[1], img.shape[0]], False
    x, y, w, h = bbox
    return scale_image(img[y:y + h, x:x + w]), suggest_roi(bbox), [w, h], True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("aalc", type=Path, help="AALC clone 根目錄")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    images = args.aalc / "assets" / "images" / "default"
    if not images.is_dir():
        print(f"not found: {images}", file=sys.stderr)
        return 1
    commit = subprocess.run(
        ["git", "-C", str(args.aalc), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()

    out_root = ROOT / "resources" / "templates"
    fixtures = ROOT / "tests" / "fixtures" / "screens" / "aalc"
    entries: dict[str, dict] = {}
    fixture_entries: list[dict] = []
    missing: list[str] = []
    for row in ASSETS:
        src_rel, logical_id, scene = row[0], row[1], row[2]
        threshold = row[3] if len(row) > 3 else DEFAULT_THRESHOLD
        src = images / (src_rel + ".png")
        img = read_image(src) if src.exists() else None
        if img is None:
            missing.append(src_rel)
            continue
        lang = "en" if src_rel.startswith("en/") else "shared"
        category, name = logical_id.split(".", 1)
        tmpl, roi, orig_size, masked = import_asset(img)
        rel = f"{lang}/{category}/{name}.png"
        entries[logical_id] = {
            "language": lang,
            "category": category,
            "file": rel,
            "source": f"assets/images/default/{src_rel}.png",
            "source_size": [img.shape[1], img.shape[0]],
            "element_size": orig_size,
            "masked": masked,
            "threshold": threshold,
            "roi": roi,
        }
        if args.dry_run:
            continue
        dst = out_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        write_image(dst, tmpl)
        if masked and scene:
            fx_name = f"{lang}__{category}__{name}.png"
            fixtures.mkdir(parents=True, exist_ok=True)
            write_image(fixtures / fx_name, scale_image(img))
            fixture_entries.append({"file": fx_name, "expected_scene": scene, "anchor": logical_id})

    manifest = {
        "version": 1,
        "base_size": [1920, 1080],
        "scale_from_source": SCALE,
        "source": {
            "project": "AhabAssistantLimbusCompany",
            "url": "https://github.com/KIYI671/AhabAssistantLimbusCompany",
            "commit": commit,
            "license": "AGPL-3.0",
        },
        "templates": entries,
    }
    by_cat: dict[str, int] = {}
    for e in entries.values():
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
    print(f"imported {len(entries)} templates: {json.dumps(by_cat, sort_keys=True)}")
    if missing:
        print(f"missing sources ({len(missing)}): {missing}", file=sys.stderr)
    if args.dry_run:
        return 0
    (out_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    (fixtures / "manifest.json").write_text(
        json.dumps({"fixtures": fixture_entries}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(f"fixtures: {len(fixture_entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
