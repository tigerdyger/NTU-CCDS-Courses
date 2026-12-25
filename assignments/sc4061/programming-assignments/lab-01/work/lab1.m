function results = lab1(image_dir, output_dir, stage)
%LAB1 SC4061 Lab 1: point, spatial, frequency, geometry and perceptron tasks.
%   lab1(image_dir, output_dir) runs all sections 2.1-2.7.
%   With no arguments, choose the supplied image folder in a dialog.
%   Example: lab1('images', 'lab1_results', 'all')
%   lab1(image_dir, output_dir, 'inspect') inspects the original MRT image.
%   lab1(image_dir, output_dir, 'contrast') also calls contrast_stretch.
%   lab1(image_dir, output_dir, 'point') runs sections 2.1 and 2.2.
%   lab1(image_dir, output_dir, 'spatial') runs sections 2.3 and 2.4.
%   lab1(image_dir, output_dir, 'frequency') runs section 2.5.
%   lab1(image_dir, output_dir, 'geometry') repeats section 2.6 with fixed points.
%   Use 'geometry-select' to click four cover corners and the pink-area box.
%   lab1(image_dir, output_dir, 'perceptron') runs the two-point example in 2.7.
%   Section 2.8 is the separate offline file noise_and_detail.html.
%   Requires MATLAB with Image Processing Toolbox (tested in R2026a).

if nargin < 1 || isempty(image_dir)
    image_dir = uigetdir(pwd, 'Select the folder containing the six Lab 1 JPG images');
    assert(~isequal(image_dir, 0), 'SC4061:Cancelled', 'Image folder selection cancelled.');
end
if nargin < 2 || isempty(output_dir)
    output_dir = fullfile(pwd, ...
        ['lab1_results_', char(datetime('now', 'Format', 'yyyyMMdd_HHmmss_SSS'))]);
end
if nargin < 3
    stage = 'all';
end
stage = validatestring(stage, {'all', 'inspect', 'contrast', 'point', 'spatial', ...
    'frequency', 'geometry', 'geometry-select', 'perceptron'});
assert(isfolder(image_dir), 'SC4061:MissingImages', 'Image directory not found.');
if ~isfolder(output_dir)
    mkdir(output_dir);
end
if strcmp(stage, 'all')
    required_images = {'mrt-train.jpg', 'lib-gn.jpg', 'lib-sp.jpg', ...
        'pck-int.jpg', 'primate-caged.jpg', 'book.jpg'};
    for k = 1:numel(required_images)
        assert(isfile(fullfile(image_dir, required_images{k})), ...
            'SC4061:MissingImage', 'Missing supplied image: %s', required_images{k});
    end
    toolbox = ver('images');
    results = struct('stage', 'all', 'matlab_version', version, ...
        'image_toolbox_version', toolbox.Version);
    stages = {'point', 'spatial', 'frequency', 'geometry', 'perceptron'};
    for k = 1:numel(stages)
        name = stages{k};
        results.(name) = lab1(image_dir, fullfile(output_dir, name), name);
    end
    write_results(results, output_dir, 'all_results.json');
    fprintf('Sections 2.1-2.7 complete. Outputs: %s\n', output_dir);
    return;
end
if strcmp(stage, 'spatial')
    results = run_spatial_filtering(image_dir, output_dir);
    write_results(results, output_dir, 'spatial_results.json');
    return;
end
if strcmp(stage, 'frequency')
    results = run_frequency_filtering(image_dir, output_dir);
    write_results(results, output_dir, 'frequency_results.json');
    return;
end
if ismember(stage, {'geometry', 'geometry-select'})
    results = run_geometry(image_dir, output_dir, strcmp(stage, 'geometry-select'));
    write_results(results, output_dir, 'geometry_results.json');
    return;
end
if strcmp(stage, 'perceptron')
    results = run_perceptron_example(output_dir);
    write_results(results, output_dir, 'perceptron_results.json');
    return;
end
input_file = fullfile(image_dir, 'mrt-train.jpg');
Pc = imread(input_file);
assert(isa(Pc, 'uint8') && ndims(Pc) == 3 && size(Pc, 3) == 3, ...
    'SC4061:UnexpectedInput', 'Expected an RGB uint8 image.');
P = rgb2gray(Pc);
results = struct();
results.stage = stage;
results.matlab_version = version;
toolbox = ver('images');
results.image_toolbox_version = toolbox.Version;
results.rgb_size = size(Pc);
results.gray_size = size(P);
results.input_class = class(P);
results.gray_min = double(min(P(:)));
results.gray_max = double(max(P(:)));
results.distinct_gray_levels = numel(unique(P(:)));
results.contrast_implemented = false;
results.histogram_equalization_implemented = false;

fprintf('RGB image: %d x %d x %d, %s\n', size(Pc), class(Pc));
fprintf('Grayscale image: %d x %d, min=%g, max=%g\n', ...
    size(P, 1), size(P, 2), results.gray_min, results.gray_max);
imwrite(P, fullfile(output_dir, 'mrt_grayscale.png'));
save_input_overview(Pc, P, output_dir);

if ismember(stage, {'contrast', 'point'})
    P2 = contrast_stretch(P);
    assert(isequal(size(P2), size(P)) && all(isfinite(P2(:))), ...
        'SC4061:InvalidContrastOutput', 'Contrast output must be finite and preserve size.');
    assert(min(P2(:)) >= -1e-10 && max(P2(:)) <= 255 + 1e-10, ...
        'SC4061:InvalidContrastRange', 'Contrast output must remain in [0,255].');
    results.contrast_min = min(P2(:));
    results.contrast_max = max(P2(:));
    if results.gray_max > results.gray_min
        assert(abs(results.contrast_min) < 1e-10 && abs(results.contrast_max - 255) < 1e-10, ...
            'SC4061:IncompleteStretch', 'Nonconstant input must map to both endpoints.');
    end
    imwrite(uint8(P2), fullfile(output_dir, 'mrt_contrast.png'));
    results.contrast_implemented = true;
    fprintf('Contrast-stretched range: %.12g to %.12g\n', results.contrast_min, results.contrast_max);
end

if strcmp(stage, 'point')
    % Equalize the ORIGINAL grayscale image, as specified in section 2.2.
    [P3, mapping_once] = histeq(P, 255);
    [P4, mapping_twice] = histeq(P3, 255);
    assert(isa(P3, 'uint8') && isa(P4, 'uint8') ...
        && isequal(size(P3), size(P), size(P4)));
    imwrite(P3, fullfile(output_dir, 'mrt_equalized_once.png'));
    imwrite(P4, fullfile(output_dir, 'mrt_equalized_twice.png'));
    save(fullfile(output_dir, 'point_arrays.mat'), ...
        'P', 'P2', 'P3', 'P4', 'mapping_once', 'mapping_twice');
    results.histogram_equalization_implemented = true;
    results.equalization_target_levels = 255;
    results.equalized_once_range = double([min(P3(:)), max(P3(:))]);
    results.equalized_twice_range = double([min(P4(:)), max(P4(:))]);
    results.equalized_once_distinct_levels = numel(unique(P3(:)));
    results.equalized_twice_distinct_levels = numel(unique(P4(:)));
    difference = double(P4) - double(P3);
    results.second_pass_changed_pixels = nnz(difference);
    results.second_pass_changed_fraction = nnz(difference) / numel(P);
    results.second_pass_max_absolute_change = max(abs(difference(:)));
    results.second_pass_mean_absolute_change = mean(abs(difference(:)));
    results.second_pass_identical = isequal(P3, P4);
    save_point_comparison(P, P2, P3, P4, output_dir);
    save_equalization_histograms(P, P3, P4, output_dir);
    fprintf('Second equalization: %d/%d pixels changed, max absolute change=%g\n', ...
        results.second_pass_changed_pixels, numel(P), results.second_pass_max_absolute_change);
end

if strcmp(stage, 'inspect')
    record_name = 'input_check.json';
else
    record_name = [stage, '_results.json'];
end
write_results(results, output_dir, record_name);
end

function w = perceptron_step(w, x, label, alpha)
score = w' * x;
if label * score <= 0
    w = w + alpha * label * x;
end
end

function w = delta_step(w, x, label, alpha)
score = w' * x;
w = w + alpha * (label - score) * x;
end

function run = train_perceptron_example(X, labels, algorithm, alpha, max_epochs, tolerance)
% Columns are augmented samples, visited cyclically without shuffling.
% One epoch visits every sample; all epoch metrics use the final frozen w.
w = zeros(size(X, 1), 1);
sample_count = size(X, 2);
max_steps = sample_count * max_epochs;
weight_history = zeros(numel(w), max_steps + 1);
score_before_history = zeros(1, max_steps);
updated_history = false(1, max_steps);
epoch_updates = zeros(1, max_epochs + 1);
epoch_mistakes = zeros(1, max_epochs + 1);
epoch_loss = zeros(1, max_epochs + 1);
epoch_max_residual = zeros(1, max_epochs + 1);
epoch_mistakes(1) = nnz(labels .* (X' * w) <= 0);
epoch_loss(1) = 0.5 * mean((labels - X' * w).^2);
epoch_max_residual(1) = max(abs(labels - X' * w));
converged = false;
for epoch = 1:max_epochs
    updates = 0;
    for i = 1:sample_count
        step = (epoch - 1) * sample_count + i;
        old_w = w;
        score_before_history(step) = w' * X(:, i);
        if algorithm == 1
            w = perceptron_step(w, X(:, i), labels(i), alpha);
        else
            w = delta_step(w, X(:, i), labels(i), alpha);
        end
        assert(all(isfinite(w)), 'SC4061:NonfiniteWeights', ...
            'Training produced non-finite weights; check the learning rate.');
        weight_history(:, step + 1) = w;
        updated_history(step) = any(w ~= old_w);
        updates = updates + updated_history(step);
    end
    scores = X' * w;
    residuals = labels - scores;
    epoch_updates(epoch + 1) = updates;
    epoch_mistakes(epoch + 1) = nnz(labels .* scores <= 0);
    epoch_loss(epoch + 1) = 0.5 * mean(residuals.^2);
    epoch_max_residual(epoch + 1) = max(abs(residuals));
    if algorithm == 1
        converged = updates == 0;
    else
        converged = epoch_max_residual(epoch + 1) <= tolerance;
    end
    if converged
        break;
    end
end
if algorithm == 1
    stopping_rule = 'A complete epoch with no weight updates; zero score requires an update';
else
    stopping_rule = 'Maximum absolute score residual over both samples is at most tolerance';
end
run = struct('algorithm', algorithm, 'alpha', alpha, 'max_epochs', max_epochs, ...
    'residual_tolerance', tolerance, 'stopping_rule', stopping_rule, ...
    'converged', converged, 'epochs', epoch, 'sample_visits', step, ...
    'weight_updates', nnz(updated_history(1:step)), 'initial_weights', zeros(size(w)), ...
    'final_weights', w, 'final_scores', scores, ...
    'final_predictions', sign(scores), 'final_correct', nnz(labels .* scores > 0), ...
    'final_half_mean_squared_error', epoch_loss(epoch + 1), ...
    'final_max_residual', epoch_max_residual(epoch + 1), ...
    'weight_history', weight_history(:, 1:step+1), ...
    'score_before_history', score_before_history(1:step), ...
    'updated_history', updated_history(1:step), ...
    'epoch_updates', epoch_updates(1:epoch+1), ...
    'epoch_mistakes', epoch_mistakes(1:epoch+1), ...
    'epoch_loss', epoch_loss(1:epoch+1), ...
    'epoch_max_residual', epoch_max_residual(1:epoch+1));
end

function results = run_perceptron_example(output_dir)
% L1 Imaging v1 full.pdf, pages 31-35; Lab1 manual.pdf, section 2.7.
X = [3, 1; 3, 1; 1, 1];
labels = [1; -1];
% Algorithm 1 uses the lecture's alpha=1. Algorithm 2's alpha/tolerance/cap
% are explicit experiment choices, not extra numbers specified by the slides.
runs = [train_perceptron_example(X, labels, 1, 1, 5000, 0), ...
    train_perceptron_example(X, labels, 2, 0.05, 5000, 1e-6)];
assert(all([runs.converged]), 'SC4061:NotConverged', ...
    'A training run reached the iteration cap before meeting its stopping rule.');
save(fullfile(output_dir, 'perceptron_arrays.mat'), 'X', 'labels', 'runs');
save_perceptron_comparison(X, labels, runs, output_dir);
summary = rmfield(runs, {'weight_history', 'score_before_history', ...
    'updated_history', 'epoch_updates', 'epoch_mistakes', 'epoch_loss', ...
    'epoch_max_residual'});
results = struct('stage', 'perceptron', 'matlab_version', version, ...
    'source', 'L1 Imaging v1 full.pdf, PDF pages 31-35', ...
    'augmented_samples_by_column', X, 'labels', labels, ...
    'sample_order', [1, 2], 'samples_per_epoch', 2, ...
    'loss_definition', '0.5 * mean((labels - X'' * w).^2), evaluated after each complete epoch', ...
    'evaluation_scope', 'The two supplied training points only; no held-out test set', ...
    'runs', summary);
for k = 1:2
    fprintf('Algorithm %d: alpha=%g, epochs=%d, sample visits=%d, weight updates=%d\n', ...
        k, runs(k).alpha, runs(k).epochs, runs(k).sample_visits, runs(k).weight_updates);
    fprintf('  w=[%.10g %.10g %.10g], scores=[%.10g %.10g], correct=%d/2\n', ...
        runs(k).final_weights, runs(k).final_scores, runs(k).final_correct);
    fprintf('  half mean squared error=%.12g, max absolute residual=%.12g\n', ...
        runs(k).final_half_mean_squared_error, runs(k).final_max_residual);
end
end

function save_perceptron_comparison(X, labels, runs, output_dir)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1160, 570]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 1, 2, 'Padding', 'compact', 'TileSpacing', 'compact');
title(layout, 'Lecture example: two training points, zero initial weights');
axes_handle = nexttile(layout);
hold(axes_handle, 'on');
colors = [0.0, 0.35, 0.65; 0.85, 0.35, 0.05];
styles = {'-', '--'};
horizontal = linspace(0, 4, 100);
for k = 1:2
    w = runs(k).final_weights;
    assert(abs(w(2)) > 1e-10); % This two-point example has nonvertical boundaries.
    vertical = -(w(1) * horizontal + w(3)) / w(2);
    plot(axes_handle, horizontal, vertical, styles{k}, 'Color', colors(k, :), ...
        'LineWidth', 1.8, 'DisplayName', sprintf('Algorithm %d', k));
end
plot(axes_handle, X(1, labels == 1), X(2, labels == 1), 'ko', ...
    'MarkerFaceColor', 'k', 'MarkerSize', 8, 'DisplayName', '(3,3): +1');
plot(axes_handle, X(1, labels == -1), X(2, labels == -1), 'ko', ...
    'MarkerFaceColor', 'w', 'MarkerSize', 8, 'LineWidth', 1.4, 'DisplayName', '(1,1): -1');
axis(axes_handle, 'equal');
axis(axes_handle, [0, 4, 0, 4]);
grid(axes_handle, 'on');
xlabel(axes_handle, 'x_1');
ylabel(axes_handle, 'x_2');
title(axes_handle, {'Final decision boundaries', 'Both classify the two training points correctly'});
legend(axes_handle, 'Location', 'southoutside', 'NumColumns', 2);
axes_handle = nexttile(layout);
semilogy(axes_handle, 0:runs(2).epochs, runs(2).epoch_loss, ...
    'Color', colors(2, :), 'LineWidth', 1.6);
grid(axes_handle, 'on');
xlabel(axes_handle, 'Completed epochs (2 sample visits per epoch)');
ylabel(axes_handle, 'Half mean squared error over both training points');
title(axes_handle, {'Algorithm 2: continuous-score error', ...
    sprintf('alpha = 0.05; stopped after %d epochs', runs(2).epochs)});
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, 'perceptron_comparison.png'), 'Resolution', 140);
end

function [U, A, b] = solve_homography(src, dst)
% Column-vector convention: [u;v;1] is proportional to U*[x;y;1].
validateattributes(src, {'double'}, {'size', [4, 2], 'finite'});
validateattributes(dst, {'double'}, {'size', [4, 2], 'finite'});
A = zeros(8, 8);
b = zeros(8, 1);
for i = 1:4
    x = src(i, 1); y = src(i, 2);
    u = dst(i, 1); v = dst(i, 2);
    A(2*i-1, :) = [x, y, 1, 0, 0, 0, -u*x, -u*y];
    A(2*i, :)   = [0, 0, 0, x, y, 1, -v*x, -v*y];
    b(2*i-1:2*i) = [u; v];
end
assert(rank(A) == 8, 'SC4061:DegenerateCorners', ...
    'The four correspondences must determine eight independent equations.');
h = A \ b;
U = reshape([h; 1], 3, 3)';
assert(all(isfinite(U(:))) && rank(U) == 3, ...
    'SC4061:InvalidHomography', 'The projective matrix must be finite and invertible.');
end

function results = run_geometry(image_dir, output_dir, interactive)
P = imread(fullfile(image_dir, 'book.jpg'));
assert(isa(P, 'uint8') && isequal(size(P), [240, 320, 3]), ...
    'SC4061:UnexpectedBook', 'Expected the supplied 240-by-320 RGB book image.');
% Top-left, top-right, bottom-right, bottom-left, in [x=column,y=row] order.
% Recorded ginput(4) points. The original click order was BL, BR, TR, TL;
% reverse that order to match the target coordinates below. No point is moved.
src = [144.87275985663081, 29.317204301075265; ...
       307.16666666666669, 49.67562724014337; ...
       254.98028673835123, 216.8440860215054; ...
       2.0770609318996307, 159.20967741935485];
selection_method = 'Recorded ginput(4) corners reordered to TL, TR, BR, BL';
if interactive
    figure_handle = figure('Name', 'SC4061 - 1 of 2 - Select the four cover corners', ...
        'NumberTitle', 'off', 'WindowStyle', 'normal', 'Visible', 'on', ...
        'Position', [80, 80, 960, 740], 'MenuBar', 'none', 'ToolBar', 'none');
    close_figure = onCleanup(@() close(figure_handle));
    imshow(P, 'InitialMagnification', 'fit');
    title({'Click the FOUR corners of the BOOK COVER', ...
        'Order: top-left, top-right, bottom-right, bottom-left'});
    drawnow;
    fprintf('WAITING FOR FOUR COVER CORNERS: top-left, top-right, bottom-right, bottom-left.\n');
    [X, Y] = ginput(4);
    assert(numel(X) == 4, 'SC4061:IncompleteSelection', 'Select all four corners.');
    src = [X, Y];
    selection_method = 'Four cover corners selected interactively with ginput(4)';
    % Keep the actual clicks even if a later correspondence check fails.
    save(fullfile(output_dir, 'ginput_corners_raw.mat'), 'src');
    clear close_figure;
end
assert(all(src(:, 1) >= 1 & src(:, 1) <= size(P, 2)) ...
    && all(src(:, 2) >= 1 & src(:, 2) <= size(P, 1)), ...
    'SC4061:OutsideImage', 'Cover corners must be inside the source image.');
% A4 physical boundaries, in mm, in exactly the same corner order.
dst = [0, 0; 210, 0; 210, 297; 0, 297];
[U, A, b] = solve_homography(src, dst);
w = U * [src'; ones(1, 4)];
denominators = w(3, :);
assert(all(denominators > 1e-10) || all(denominators < -1e-10), ...
    'SC4061:CrossedHorizon', 'The projective horizon must not cross the cover.');
w = w ./ w(3, :);
mapped = w(1:2, :)';
corner_errors_mm = vecnorm(mapped - dst, 2, 2);
assert(max(corner_errors_mm) < 1e-8, ...
    'SC4061:CornerMismatch', 'The solved matrix did not reproduce the target corners.');

% Modern API uses column vectors; the manual's maketform would require U'.
T = projtform2d(U);
assert(max(abs(transformPointsForward(T, src) - mapped), [], 'all') < 1e-8);
% World limits are pixel BOUNDARIES. Centers are 0.5,1.5,... mm, not 0,1,... .
Rout = imref2d([297, 210], [0, 210], [0, 297]);
P2 = imwarp(P, T, 'linear', 'OutputView', Rout, 'FillValues', 0);
assert(isequal(size(P2), [297, 210, 3]));
assert(Rout.PixelExtentInWorldX == 1 && Rout.PixelExtentInWorldY == 1);

% Section 2.6(f) permits any identification method. This is a visual box,
% not automated detection, pixel-perfect segmentation, or a measured object size.
pink_box_mm = [146, 153, 32, 31]; % [left,top,width,height] in rectified world mm.
if interactive
    figure_handle = figure('Name', 'SC4061 - 2 of 2 - Identify the pink screen area', ...
        'NumberTitle', 'off', 'WindowStyle', 'normal', 'Visible', 'on', ...
        'Position', [120, 60, 620, 780], 'MenuBar', 'none', 'ToolBar', 'none');
    close_figure = onCleanup(@() close(figure_handle));
    imshow(P2, Rout, 'InitialMagnification', 'fit');
    axis on;
    title({'Click TWO opposite corners around the pink screen', ...
        'The pink screen is between Nanyang and 2001'});
    drawnow;
    fprintf('WAITING FOR PINK BOX: click two opposite corners around the pink screen.\n');
    [X, Y] = ginput(2);
    assert(numel(X) == 2, 'SC4061:IncompleteSelection', 'Select both box corners.');
    pink_box_mm = [min(X), min(Y), abs(diff(X)), abs(diff(Y))];
    clear close_figure;
end
assert(all(isfinite(pink_box_mm)) && all(pink_box_mm(1:2) >= 0) ...
    && all(pink_box_mm(3:4) > 0) ...
    && pink_box_mm(1) + pink_box_mm(3) <= 210 ...
    && pink_box_mm(2) + pink_box_mm(4) <= 297, ...
    'SC4061:InvalidPinkBox', 'The pink-area box must lie inside the rectified image.');
% Include pixel centers inside the annotated world-coordinate rectangle.
columns = find((0.5:209.5) >= pink_box_mm(1) ...
    & (0.5:209.5) <= pink_box_mm(1) + pink_box_mm(3));
rows = find((0.5:296.5) >= pink_box_mm(2) ...
    & (0.5:296.5) <= pink_box_mm(2) + pink_box_mm(4));
assert(~isempty(rows) && ~isempty(columns), ...
    'SC4061:EmptyPinkBox', 'The pink-area box must contain at least one pixel center.');
pink_crop = P2(rows, columns, :);
imwrite(P, fullfile(output_dir, 'book_original.png'));
imwrite(P2, fullfile(output_dir, 'book_rectified.png'));
imwrite(pink_crop, fullfile(output_dir, 'book_pink_crop.png'));
save(fullfile(output_dir, 'book_arrays.mat'), 'P', 'P2', 'src', 'dst', ...
    'U', 'A', 'b', 'mapped', 'corner_errors_mm', 'pink_box_mm', ...
    'pink_crop', 'rows', 'columns', 'selection_method');
save_geometry_comparison(P, P2, Rout, src, pink_box_mm, output_dir);
results = struct('stage', 'geometry', 'source_corners_xy', src, ...
    'target_corners_mm', dst, 'selection_method', selection_method, ...
    'homography', U, 'corner_errors_mm', corner_errors_mm, ...
    'output_size', size(P2), 'mm_per_pixel', [1, 1], ...
    'x_world_limits_mm', Rout.XWorldLimits, 'y_world_limits_mm', Rout.YWorldLimits, ...
    'first_pixel_center_mm', [0.5, 0.5], 'interpolation', 'bilinear', ...
    'pink_box_xywh_mm', pink_box_mm, 'pink_identification_method', 'Manual visual bounding box', ...
    'calibration_note', 'Exact grid scale under the A4 assumption; source corner positions are approximate');
fprintf('Homography U (column-vector convention):\n');
disp(U);
fprintf('Maximum corner reprojection error: %.3g mm\n', max(corner_errors_mm));
fprintf('Rectified RGB image: 297 rows x 210 columns, 1 mm/pixel in both axes.\n');
fprintf('Pink-area box [left, top, width, height] in mm: [%g %g %g %g]\n', pink_box_mm);
end

function save_geometry_comparison(P, P2, Rout, src, pink_box_mm, output_dir)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1150, 660]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 1, 2, 'Padding', 'compact', 'TileSpacing', 'compact');
title(layout, 'Book perspective correction');
axes_handle = nexttile(layout);
imshow(P, 'Parent', axes_handle, 'InitialMagnification', 'fit');
hold(axes_handle, 'on');
order = [1, 2, 3, 4, 1];
plot(axes_handle, src(order, 1), src(order, 2), 'm-o', 'LineWidth', 1.2, 'MarkerSize', 4);
for k = 1:4
    text(axes_handle, src(k, 1), src(k, 2) - 9, num2str(k), ...
        'HorizontalAlignment', 'center', 'Color', 'yellow', 'BackgroundColor', 'black');
end
title(axes_handle, {'Original: 320 x 240 pixels', 'Four approximate cover corners'});
axes_handle = nexttile(layout);
imshow(P2, Rout, 'Parent', axes_handle, 'InitialMagnification', 'fit');
axis(axes_handle, 'on');
hold(axes_handle, 'on');
rectangle(axes_handle, 'Position', pink_box_mm, 'EdgeColor', 'r', 'LineWidth', 1.4);
xlabel(axes_handle, 'u (mm)');
ylabel(axes_handle, 'v (mm)');
title(axes_handle, {'Rectified: 210 x 297 pixels, 1 mm/pixel', 'Red box: visually identified pink screen'});
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, 'book_geometry_comparison.png'), 'Resolution', 140);
end

function save_input_overview(Pc, P, output_dir)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1000, 760]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 2, 2, 'Padding', 'compact', 'TileSpacing', 'compact');

axes_handle = nexttile(layout);
imshow(Pc, 'Parent', axes_handle, 'InitialMagnification', 'fit');
title(axes_handle, 'Original RGB image');
axes_handle = nexttile(layout);
imshow(P, 'Parent', axes_handle, 'InitialMagnification', 'fit');
title(axes_handle, sprintf('Grayscale: min = %d, max = %d', min(P(:)), max(P(:))));

for bins = [10, 256]
    [counts, centers] = imhist(P, bins);
    assert(sum(counts) == numel(P), 'Histogram lost pixels.');
    axes_handle = nexttile(layout);
    bar(axes_handle, centers, counts, 1, 'FaceColor', [0.2, 0.4, 0.6]);
    xlim(axes_handle, [-15, 270]);
    xlabel(axes_handle, 'Intensity bin center');
    ylabel(axes_handle, 'Pixel count');
    title(axes_handle, sprintf('Original grayscale histogram: %d bins', bins));
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, 'mrt_input_overview.png'), 'Resolution', 140);
end

function save_point_comparison(P, P2, P3, P4, output_dir)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1040, 780]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 2, 2, 'Padding', 'compact', 'TileSpacing', 'compact');
images = {P, uint8(P2), P3, P4};
labels = {'Original grayscale', 'Linear contrast stretch', ...
    'Histogram equalization: once', 'Histogram equalization: twice'};
for index = 1:4
    axes_handle = nexttile(layout);
    % All are uint8, so imshow uses the same [0,255] display scale.
    imshow(images{index}, 'Parent', axes_handle, 'InitialMagnification', 'fit');
    title(axes_handle, labels{index});
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, 'mrt_point_comparison.png'), 'Resolution', 140);
end

function save_equalization_histograms(P, P3, P4, output_dir)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1000, 950]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 3, 2, 'Padding', 'compact', 'TileSpacing', 'compact');
images = {P, P3, P4};
labels = {'Original', 'Equalized once', 'Equalized twice'};
bin_counts = [10, 256];
for column = 1:2
    bins = bin_counts(column);
    counts = zeros(bins, 3);
    for row = 1:3
        [counts(:, row), centers] = imhist(images{row}, bins);
        assert(sum(counts(:, row)) == numel(P), 'Histogram lost pixels.');
    end
    maximum_count = max(counts(:));
    for row = 1:3
        axes_handle = nexttile(layout, (row - 1) * 2 + column);
        bar(axes_handle, centers, counts(:, row), 1, 'FaceColor', [0.2, 0.4, 0.6]);
        xlim(axes_handle, [-15, 270]);
        ylim(axes_handle, [0, 1.08 * maximum_count]);
        xlabel(axes_handle, 'Intensity bin center');
        ylabel(axes_handle, 'Pixel count');
        title(axes_handle, sprintf('%s: %d bins', labels{row}, bins));
    end
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, 'mrt_equalization_histograms.png'), 'Resolution', 140);
end

function P2 = contrast_stretch(P)
% The nonconstant-image calculation is the two-line task in manual 2.1(d).
D = double(P);
low = min(D(:));
high = max(D(:));
if high == low
    % A constant image has no contrast; use a defined result rather than 0/0.
    P2 = zeros(size(D));
    return;
end
P2 = D - low;
P2 = P2 * (255 / (high - low));
end

function H = gaussian_kernel(sigma)
validateattributes(sigma, {'numeric'}, {'scalar', 'real', 'finite', 'positive'});
[X, Y] = meshgrid(-2:2, -2:2);
H = exp(-(X.^2 + Y.^2) / (2 * sigma^2));
H = H / sum(H(:));
end

function results = run_spatial_filtering(image_dir, output_dir)
H1 = gaussian_kernel(1);
H2 = gaussian_kernel(2);
assert(abs(sum(H1(:)) - 1) < 1e-12 && abs(sum(H2(:)) - 1) < 1e-12);
save(fullfile(output_dir, 'gaussian_kernels.mat'), 'H1', 'H2');
save_gaussian_meshes(H1, H2, output_dir);

results = struct();
results.stage = 'spatial';
results.matlab_version = version;
toolbox = ver('images');
results.image_toolbox_version = toolbox.Version;
results.gaussian_size = [5, 5];
results.gaussian_sigmas = [1, 2];
results.gaussian_sums = [sum(H1(:)), sum(H2(:))];
results.gaussian_center_weights = [H1(3, 3), H2(3, 3)];
results.median_window_sizes = [3, 5];
results.padding = 'zero for both conv2 same and medfilt2';
results.display = 'uint8 images with the same fixed [0,255] intensity scale';
results.quality_reference = 'No clean reference supplied; no PSNR or accuracy claimed.';
results.noise_labels = 'Manual: additive Gaussian for lib-gn, additive speckle for lib-sp.';
results.images = struct('input_file', {}, 'size', {}, ...
    'crop_row_range', {}, 'crop_column_range', {});

for name = {'lib-gn', 'lib-sp'}
    stem = name{1};
    P = imread(fullfile(image_dir, [stem, '.jpg']));
    assert(isa(P, 'uint8') && ismatrix(P), ...
        'SC4061:UnexpectedNoiseInput', 'Expected a grayscale uint8 noise image.');
    D = double(P);
    % Both methods use zero padding and preserve the input dimensions.
    G1 = conv2(D, H1, 'same');
    G2 = conv2(D, H2, 'same');
    M3 = medfilt2(P, [3, 3], 'zeros');
    M5 = medfilt2(P, [5, 5], 'zeros');
    assert(isequal(size(P), size(G1), size(G2), size(M3), size(M5)));
    for filtered = {G1, G2, M3, M5}
        values = double(filtered{1});
        assert(all(isfinite(values(:))) && min(values(:)) >= -1e-10 ...
            && max(values(:)) <= 255 + 1e-10);
    end
    save(fullfile(output_dir, [stem, '_arrays.mat']), 'P', 'G1', 'G2', 'M3', 'M5');
    imwrite(P, fullfile(output_dir, [stem, '_original.png']));
    imwrite(uint8(G1), fullfile(output_dir, [stem, '_gaussian_sigma1.png']));
    imwrite(uint8(G2), fullfile(output_dir, [stem, '_gaussian_sigma2.png']));
    imwrite(M3, fullfile(output_dir, [stem, '_median3.png']));
    imwrite(M5, fullfile(output_dir, [stem, '_median5.png']));

    % Identical central ROI for every filter; it excludes zero-padding edges.
    crop_rows = (floor(size(P, 1) / 3) + 1):ceil(2 * size(P, 1) / 3);
    crop_cols = (floor(size(P, 2) / 3) + 1):ceil(2 * size(P, 2) / 3);
    images = {P, uint8(G1), uint8(G2), P, M3, M5};
    save_filter_comparison(images, stem, output_dir, [], []);
    save_filter_comparison(images, stem, output_dir, crop_rows, crop_cols);
    info = struct('input_file', [stem, '.jpg'], 'size', size(P), ...
        'crop_row_range', [crop_rows(1), crop_rows(end)], ...
        'crop_column_range', [crop_cols(1), crop_cols(end)]);
    results.images(end + 1) = info;
    fprintf('%s: %d x %d; two Gaussian and two median outputs saved.\n', ...
        stem, size(P, 1), size(P, 2));
end
fprintf('Gaussian center weights: sigma=1 %.9f, sigma=2 %.9f; both sums=1.\n', ...
    H1(3, 3), H2(3, 3));
end

function save_gaussian_meshes(H1, H2, output_dir)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1080, 470]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 1, 2, 'Padding', 'compact', 'TileSpacing', 'compact');
[X, Y] = meshgrid(-2:2, -2:2);
kernels = {H1, H2};
for index = 1:2
    axes_handle = nexttile(layout);
    mesh(axes_handle, X, Y, kernels{index});
    xlim(axes_handle, [-2, 2]);
    ylim(axes_handle, [-2, 2]);
    zlim(axes_handle, [0, 1.05 * max(H1(:))]);
    clim(axes_handle, [0, max(H1(:))]);
    xlabel(axes_handle, 'x offset');
    ylabel(axes_handle, 'y offset');
    zlabel(axes_handle, 'Weight');
    title(axes_handle, sprintf('5 x 5 Gaussian: sigma = %d, sum = 1', index));
    view(axes_handle, 40, 30);
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, 'gaussian_kernels.png'), 'Resolution', 140);
end

function save_filter_comparison(images, stem, output_dir, rows, cols)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1440, 740]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 2, 3, 'Padding', 'compact', 'TileSpacing', 'compact');
labels = {'Original', 'Gaussian 5 x 5, sigma = 1', 'Gaussian 5 x 5, sigma = 2', ...
    'Original (repeated)', 'Median 3 x 3', 'Median 5 x 5'};
suffix = '_comparison.png';
heading = [stem, ': zero padding, fixed 0-255 display range'];
if ~isempty(rows)
    suffix = '_crop_comparison.png';
    heading = sprintf('%s: same central crop, rows %d-%d, columns %d-%d', ...
        stem, rows(1), rows(end), cols(1), cols(end));
end
title(layout, heading, 'Interpreter', 'none');
for index = 1:6
    axes_handle = nexttile(layout);
    display_image = images{index};
    if ~isempty(rows)
        display_image = display_image(rows, cols);
    end
    imshow(display_image, 'Parent', axes_handle, 'InitialMagnification', 'fit');
    title(axes_handle, labels{index});
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, [stem, suffix]), 'Resolution', 140);
end

function write_results(results, output_dir, record_name)
file_id = fopen(fullfile(output_dir, record_name), 'w', 'n', 'UTF-8');
assert(file_id ~= -1, 'SC4061:CannotSave', 'Cannot write experiment record.');
close_file = onCleanup(@() fclose(file_id));
fprintf(file_id, '%s\n', jsonencode(results, 'PrettyPrint', true));
end

function [Pclean, F, H] = remove_interference(P, peaks)
% Manual 2.5(d-e): two conjugate 5-by-5 neighborhoods in the unshifted FFT.
validate_notch_peaks(peaks, size(P));
assert(all(peaks(:, 1) >= 3 & peaks(:, 1) <= size(P, 1) - 2) ...
    && all(peaks(:, 2) >= 3 & peaks(:, 2) <= size(P, 2) - 2), ...
    'SC4061:NotchAtBoundary', 'The 5-by-5 neighborhoods must fit inside F.');
F = fft2(double(P));
H = ones(size(P));
for k = 1:size(peaks, 1)
    r = peaks(k, 1);
    c = peaks(k, 2);
    F(r-2:r+2, c-2:c+2) = 0;
    H(r-2:r+2, c-2:c+2) = 0;
end
Pclean = real(ifft2(F));
end

function validate_notch_peaks(peaks, image_size)
validateattributes(peaks, {'numeric'}, ...
    {'2d', 'ncols', 2, 'nonempty', 'real', 'finite', 'integer', 'positive'});
assert(all(peaks(:, 1) <= image_size(1)) && all(peaks(:, 2) <= image_size(2)));
partners = mod(-(peaks - 1), image_size) + 1;
assert(all(ismember(partners, peaks, 'rows')), ...
    'SC4061:UnpairedNotches', 'Notch centers must include their conjugate partners.');
assert(~any(all(peaks == [1, 1], 2)), ...
    'SC4061:DCNotch', 'Do not select the DC component as interference.');
end

function H = smooth_notch_mask(image_size, peaks, sigma)
% Improvement attempt: smooth Gaussian-shaped attenuation around each peak.
% sigma is measured in frequency bins, not spatial pixels.
validate_notch_peaks(peaks, image_size);
validateattributes(sigma, {'numeric'}, {'scalar', 'real', 'finite', 'positive'});
[cols, rows] = meshgrid(1:image_size(2), 1:image_size(1));
H = ones(image_size);
for k = 1:size(peaks, 1)
    dr = abs(rows - peaks(k, 1));
    dc = abs(cols - peaks(k, 2));
    % Frequency indices wrap around: use periodic distances near FFT edges.
    dr = min(dr, image_size(1) - dr);
    dc = min(dc, image_size(2) - dc);
    H = H .* (1 - exp(-(dr.^2 + dc.^2) / (2 * sigma^2)));
end
H(1, 1) = 1; % Preserve mean intensity exactly, before display quantization.
end

function results = run_frequency_filtering(image_dir, output_dir)
results = struct();
results.stage = 'frequency';
results.matlab_version = version;
results.coordinate_convention = 'MATLAB 1-based [row,column] in the unshifted FFT';
results.baseline = 'Zero 5-by-5 neighborhoods around one conjugate peak pair';
results.improvement_attempt = 'Smooth notch attenuation; a second pair for the fence image';
results.display = 'Common uint8 scale, rounded/clipped to [0,255]; raw double arrays retained';
results.quality_reference = 'No clean reference; frequency attenuation is not a restoration accuracy score';
names = {'pck-int', 'primate-caged'};
% Fixed coordinates read from these supplied 256-by-256 image spectra.
baseline_peaks = {[17, 249; 241, 9], [6, 247; 252, 11]};
improvement_peaks = {baseline_peaks{1}, [6, 247; 252, 11; 10, 236; 248, 22]};
sigmas = [3, 2];
for index = 1:2
    stem = names{index};
    input_image = imread(fullfile(image_dir, [stem, '.jpg']));
    P = input_image;
    if ndims(P) == 3
        P = rgb2gray(P);
    end
    assert(isa(P, 'uint8') && isequal(size(P), [256, 256]), ...
        'SC4061:UnexpectedFrequencyInput', 'Fixed peak coordinates require the supplied 256-by-256 image.');
    peaks = baseline_peaks{index};
    extra_peaks = improvement_peaks{index};
    sigma = sigmas(index);
    F0 = fft2(double(P));
    local_maxima = imregionalmax(abs(F0).^2);
    selected_indices = sub2ind(size(P), extra_peaks(:, 1), extra_peaks(:, 2));
    assert(all(local_maxima(selected_indices)), ...
        'SC4061:PeakLocationMismatch', 'Selected centers are not local power maxima in this input.');
    [P5, F5, H5] = remove_interference(P, peaks);
    Hsmooth = smooth_notch_mask(size(P), extra_peaks, sigma);
    Fsmooth = F0 .* Hsmooth;
    Psmooth = real(ifft2(Fsmooth));
    base_metrics = frequency_metrics(P, P5, F5, H5);
    smooth_metrics = frequency_metrics(P, Psmooth, Fsmooth, Hsmooth);
    info = struct('input_file', [stem, '.jpg'], 'input_size', size(input_image), ...
        'processing_size', size(P), 'peaks', peaks, ...
        'shifted_peaks', mod(peaks - 1 + floor(size(P)/2), size(P)) + 1, ...
        'smooth_peaks', extra_peaks, 'smooth_sigma_bins', sigma, ...
        'baseline_metrics', base_metrics, 'smooth_metrics', smooth_metrics);
    if index == 1
        results.images = info;
    else
        results.images(index) = info;
    end
    save(fullfile(output_dir, [stem, '_arrays.mat']), ...
        'P', 'F0', 'F5', 'Fsmooth', 'H5', 'Hsmooth', 'P5', 'Psmooth', ...
        'peaks', 'extra_peaks', 'sigma');
    imwrite(P, fullfile(output_dir, [stem, '_original.png']));
    imwrite(uint8(P5), fullfile(output_dir, [stem, '_notch5.png']));
    imwrite(uint8(Psmooth), fullfile(output_dir, [stem, '_smooth_notch.png']));
    save_frequency_figures(P, P5, Psmooth, F0, F5, Fsmooth, H5, Hsmooth, ...
        stem, sigma, size(extra_peaks, 1)/2, output_dir);
    fprintf('%s: 5x5 and smooth notch outputs; maximum imaginary residuals %.3g / %.3g.\n', ...
        stem, base_metrics.max_imaginary_residual, smooth_metrics.max_imaginary_residual);
end
end

function metrics = frequency_metrics(P, reconstructed, F, H)
z = ifft2(F);
partner_rows = mod(-(0:size(P, 1)-1), size(P, 1)) + 1;
partner_cols = mod(-(0:size(P, 2)-1), size(P, 2)) + 1;
partner_mask = H(partner_rows, partner_cols);
mask_error = max(abs(H(:) - partner_mask(:)));
imaginary_error = max(abs(imag(z(:))));
mean_error = abs(mean(reconstructed(:)) - mean(double(P(:))));
assert(all(isfinite(reconstructed(:))) && all(isfinite(F(:))));
assert(mask_error < 1e-12 && imaginary_error < 1e-10 && mean_error < 1e-10);
assert(H(1, 1) == 1 && min(H(:)) >= 0 && max(H(:)) <= 1);
metrics = struct('raw_range', [min(reconstructed(:)), max(reconstructed(:))], ...
    'max_imaginary_residual', imaginary_error, 'mask_symmetry_error', mask_error, ...
    'mean_intensity_error', mean_error, 'zeroed_frequency_bins', nnz(H == 0), ...
    'below_zero_pixels', nnz(reconstructed < 0), ...
    'above_255_pixels', nnz(reconstructed > 255));
end

function save_frequency_figures(P, P5, Psmooth, F0, F5, Fsmooth, H5, Hsmooth, ...
    stem, sigma, pair_count, output_dir)
figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1280, 470]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 1, 3, 'Padding', 'compact', 'TileSpacing', 'compact');
labels = {'Original', 'Hard 5 x 5 notches: one pair', ...
    sprintf('Smooth notches: %d pair(s), sigma = %g', pair_count, sigma)};
title(layout, [stem, ': reconstruction, common 0-255 display scale'], 'Interpreter', 'none');
images = {P, uint8(P5), uint8(Psmooth)};
for index = 1:3
    axes_handle = nexttile(layout);
    imshow(images{index}, 'Parent', axes_handle, 'InitialMagnification', 'fit');
    title(axes_handle, labels{index});
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, [stem, '_comparison.png']), 'Resolution', 140);
clear close_figure;

figure_handle = figure('Visible', 'off', 'Position', [100, 100, 1220, 850]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 2, 3, 'Padding', 'compact', 'TileSpacing', 'compact');
title(layout, [stem, ': power spectra, common color scale'], 'Interpreter', 'none');
spectra = {abs(F0).^2, abs(F5).^2, abs(Fsmooth).^2};
color_max = max(spectra{1}(:).^0.1);
for row = 1:2
    for column = 1:3
        axes_handle = nexttile(layout);
        values = spectra{column}.^0.1;
        if row == 1
            values = fftshift(values);
            prefix = 'Shifted';
        else
            prefix = 'Unshifted';
        end
        imagesc(axes_handle, values);
        axis(axes_handle, 'image');
        colormap(axes_handle, parula);
        clim(axes_handle, [0, color_max]);
        xlabel(axes_handle, 'Column');
        ylabel(axes_handle, 'Row');
        title(axes_handle, {labels{column}, [prefix, ' S^{0.1}']});
    end
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, [stem, '_spectra.png']), 'Resolution', 140);
clear close_figure;

figure_handle = figure('Visible', 'off', 'Position', [100, 100, 850, 470]);
close_figure = onCleanup(@() close(figure_handle));
layout = tiledlayout(figure_handle, 1, 2, 'Padding', 'compact', 'TileSpacing', 'compact');
title(layout, [stem, ': shifted masks (0 = reject, 1 = keep)'], 'Interpreter', 'none');
masks = {H5, Hsmooth};
for index = 1:2
    axes_handle = nexttile(layout);
    imagesc(axes_handle, fftshift(masks{index}), [0, 1]);
    axis(axes_handle, 'image');
    colormap(axes_handle, gray);
    xlabel(axes_handle, 'Column');
    ylabel(axes_handle, 'Row');
    title(axes_handle, labels{index + 1});
end
drawnow;
exportgraphics(figure_handle, fullfile(output_dir, [stem, '_masks.png']), 'Resolution', 140);
end
