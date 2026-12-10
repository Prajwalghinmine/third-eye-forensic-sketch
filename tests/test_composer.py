from third_eye.vision.composer import add_or_replace, layers_from_json, layers_to_json, new_layer, render
from third_eye.vision.elements import CANVAS_HEIGHT, CANVAS_WIDTH, CATEGORIES, element_data_url, list_elements


def test_every_category_has_transparent_elements():
    for category in CATEGORIES:
        elements = list_elements(category.key)
        assert elements, category.key
        assert element_data_url(elements[0].asset_id).startswith("data:image/png;base64,")


def test_new_layer_keeps_aspect_ratio_and_default_centre():
    layer = new_layer("nose/05")
    assert abs((layer.x + layer.w / 2) - 240) < 1
    assert layer.w == 62 and layer.h > 0


def test_replace_keeps_position_of_same_category():
    layers, first = add_or_replace([], "eyes/01")
    first.x += 30
    layers, second = add_or_replace(layers, "eyes/02")
    assert len(layers) == 1
    assert second.id == first.id and second.asset == "eyes/02" and second.x == first.x


def test_ears_can_be_added_twice_and_are_mirrored():
    layers, left = add_or_replace([], "ears/01")
    layers, right = add_or_replace(layers, "ears/02")
    assert len(layers) == 2
    assert abs((left.x + left.w / 2) + (right.x + right.w / 2) - CANVAS_WIDTH) < 1


def test_render_respects_z_order_and_size():
    layers, _ = add_or_replace([], "hair/07")
    layers, _ = add_or_replace(layers, "head/03")  # added after hair, still drawn under it
    image = render(layers)
    assert image.size == (CANVAS_WIDTH, CANVAS_HEIGHT)
    assert image.getpixel((5, 5)) == (255, 255, 255)
    assert [l.category for l in sorted(layers, key=lambda l: l.z)] == ["head", "hair"]


def test_rotation_and_json_roundtrip():
    layers, layer = add_or_replace([], "lips/03")
    layer.rotation = 90
    restored = layers_from_json(layers_to_json(layers))
    assert restored[0] == layers[0]
    assert render(restored).size == (CANVAS_WIDTH, CANVAS_HEIGHT)
