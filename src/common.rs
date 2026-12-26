use image::{DynamicImage, Rgb, RgbImage};
pub fn clean(im: DynamicImage) -> RgbImage {
    match im {
        DynamicImage::ImageRgb8(x) => x,
        other => {
            let src = other.into_rgba8();
            RgbImage::from_fn(src.width(), src.height(), |x, y| {
                let v = src.get_pixel(x, y);
                let a = v[3] as u32;
                Rgb(std::array::from_fn(|c| {
                    ((v[c] as u32 * a + 255 * (255 - a) + 127) / 255) as u8
                }))
            })
        }
    }
}
