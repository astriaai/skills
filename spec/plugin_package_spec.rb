require 'rspec/core'
require 'digest'
require 'fileutils'
require 'json'
require 'open3'
require 'tmpdir'

RSpec.describe 'Astria Grok package' do
  around do |example|
    Dir.mktmpdir('astria-plugin-spec-') do |directory|
      @root = directory
      source = File.expand_path('..', __dir__)
      Dir.children(source).reject { |name| ['.git', '.cache', 'dist', '__pycache__'].include?(name) }.each do |name|
        FileUtils.cp_r(File.join(source, name), directory)
      end
      example.run
    end
  end

  def run_script(name, *arguments)
    stdout, stderr, status = Open3.capture3('python3', File.join(@root, 'scripts', name), *arguments, chdir: @root)
    expect(status.success?).to be(true), "#{stdout}\n#{stderr}"
    stdout
  end

  def read_json(path)
    JSON.parse(File.read(File.join(@root, path)))
  end

  it 'packages an extractable Grok and Cursor plugin deterministically' do
    run_script('sync-plugin.py')
    version = read_json('dist/marketplace/plugins/astria-grok/.grok-plugin/plugin.json').fetch('version')
    run_script('build-plugin.py', File.join(@root, 'first'), '--target', 'grok')
    run_script('build-plugin.py', File.join(@root, 'second'), '--target', 'grok')
    archive = File.join(@root, 'first', "astria-grok-#{version}.zip")
    expect(Digest::SHA256.file(archive).hexdigest).to eq(Digest::SHA256.file(File.join(@root, 'second', File.basename(archive))).hexdigest)

    _, stderr, status = Open3.capture3('python3', '-c', 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])', archive, File.join(@root, 'extracted'))
    expect(status.success?).to be(true), stderr
    cursor = read_json('extracted/.cursor-plugin/plugin.json')
    expect(read_json('extracted/.grok-plugin/plugin.json').fetch('name')).to eq('astria')
    expect(File.directory?(File.join(@root, 'extracted', cursor.fetch('skills')))).to be(true)
    expect(read_json(File.join('extracted', cursor.fetch('mcpServers')))).to eq(read_json('extracted/.mcp.json'))
    expect(File.binread(File.join(@root, 'extracted', cursor.fetch('logo')))).to eq(File.binread(File.join(@root, 'dist/marketplace/plugins/astria/assets/logo.png')))
    expect(File.exist?(File.join(@root, 'extracted/bin'))).to be(false)
  end

  it 'excludes private workflows from the OpenAI archive' do
    run_script('build-plugin.py', File.join(@root, 'release'))
    skills = Dir.children(File.join(@root, 'dist/marketplace/plugins/astria/skills'))
    expect(skills).not_to include('behind-the-scenes', 'fashion-music-track', 'avatar', 'unique-headshot', 'headshots-from-photos', 'headshots', 'mux', 'astria-api', 'product-photoshoot', 'virtual-try-on', 'store-photoshoot', 'music-video', 'motion-design', 'storyboard', 'artboard')
    expect(skills).to contain_exactly('prompt-writing', 'packs-guide', 'navigation', 'landing-page-editor')
    skills.each do |name|
      body = File.read(File.join(@root, 'dist/marketplace/plugins/astria/skills', name, 'SKILL.md'))
      expect(body).not_to match(/\b(?:get_skill|list_skills|start_agent_run)\b/)
    end
  end

  it 'validates nullable tool arguments without accepting an invalid type' do
    run_script('sync-plugin.py')
    run_script('validate-plugin.py')
    source = File.join(@root, 'prompt-writing/SKILL.md')
    File.open(source, 'a') do |file|
      file.write("\n```json\n" + JSON.generate({ tool: 'generate_video', arguments: { video_prompt: 'A product film', video_model: 42, duration: '5', num_images: '1', aspect_ratio: '16:9', idempotency_key: 'validation-only', }, }) + "\n```\n")
    end
    run_script('sync-plugin.py')
    stdout, stderr, status = Open3.capture3('python3', File.join(@root, 'scripts/validate-plugin.py'))
    expect(status.success?).to be(false)
    expect(stdout + stderr).to include('invalid generate_video.video_model value')
  end

  it 'updates both host manifests and marketplace versions during a release' do
    run_script('set-plugin-version.py', '9.8.7')
    run_script('sync-plugin.py')
    run_script('validate-plugin.py', '--expected-version', '9.8.7')
    expect(read_json('dist/marketplace/plugins/astria-grok/.grok-plugin/plugin.json').fetch('version')).to eq('9.8.7')
    expect(read_json('dist/marketplace/plugins/astria-grok/.cursor-plugin/plugin.json').fetch('version')).to eq('9.8.7')
    # Each host reads static headers from its own field; Astria records the release from them.
    { 'astria-claude/.mcp.json' => 'headers', 'astria/.mcp.json' => 'http_headers', 'astria-gemini/gemini-extension.json' => 'headers', }.each do |config, field|
      server = read_json("dist/marketplace/plugins/#{config}").dig('mcpServers', 'astria')
      expect(server.fetch(field)).to eq('X-Astria-Plugin-Version' => '9.8.7')
    end
    ['grok', 'cursor'].each do |host|
      entry = read_json("dist/marketplace/.#{host}-plugin/marketplace.json").fetch('plugins').first
      expect(entry.fetch('version')).to eq('9.8.7')
      expect(entry.fetch('name')).to eq('astria')
    end
  end

  it 'rejects a package connecting Cursor to a different MCP server' do
    run_script('sync-plugin.py')
    File.write(File.join(@root, 'dist/marketplace/plugins/astria-grok/mcp.json'), JSON.generate({ mcpServers: { astria: { url: 'https://wrong.example/mcp', }, }, }))
    stdout, stderr, status = Open3.capture3('python3', File.join(@root, 'scripts/validate-plugin.py'))
    expect(status.success?).to be(false)
    expect(stdout + stderr).to include('Grok mcp.json is stale')
  end

  it 'rejects a marketplace that points outside the generated plugin' do
    run_script('sync-plugin.py')
    marketplace = read_json('dist/marketplace/.grok-plugin/marketplace.json')
    marketplace.fetch('plugins').first['source']['path'] = './wrong-plugin'
    File.write(File.join(@root, 'dist/marketplace/.grok-plugin/marketplace.json'), JSON.generate(marketplace))
    stdout, stderr, status = Open3.capture3('python3', File.join(@root, 'scripts/validate-plugin.py'))
    expect(status.success?).to be(false)
    expect(stdout + stderr).to include('grok marketplace source is incorrect')
  end
end
